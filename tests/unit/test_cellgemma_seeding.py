"""Replicate seeding: CPU and CUDA generators, recorded in provenance.

The GPU service is not installed here (no torch), so a recording stand-in for the
torch module is injected. This verifies the calls the runtime makes and the
provenance it attaches, not CUDA sampling itself.
"""

from __future__ import annotations

import sys
import types

import numpy as np

from cellgemma_service import runtime as runtime_module
from cellgemma_service.runtime import CellGemmaRuntime, PredictRequest, seed_generators


class _Props:
    name = "FakeGPU"
    total_memory = 24 * 1024**3
    major = 8
    minor = 9


class FakeCuda:
    def __init__(self, available: bool = True, device_count: int = 2):
        self.available = available
        self.devices = device_count
        self.manual_seed_all_calls: list[int] = []

    def is_available(self) -> bool:
        return self.available

    def device_count(self) -> int:
        return self.devices

    def manual_seed_all(self, seed: int) -> None:
        self.manual_seed_all_calls.append(int(seed))

    def get_device_properties(self, index: int):
        assert index == 0
        return _Props()


class FakeTorch:
    __version__ = "2.9.0+fake"

    class version:  # noqa: N801 - mirrors torch.version
        cuda = "12.8"

    def __init__(self, cuda_available: bool = True, device_count: int = 2):
        self.cuda = FakeCuda(cuda_available, device_count)
        self.manual_seed_calls: list[int] = []

    def manual_seed(self, seed: int) -> None:
        self.manual_seed_calls.append(int(seed))


def test_cuda_generators_are_seeded_alongside_cpu():
    torch = FakeTorch()
    record = seed_generators(torch, 41)

    assert torch.manual_seed_calls == [41]
    assert torch.cuda.manual_seed_all_calls == [41]
    assert record == {
        "seed": 41,
        "torch_manual_seed": True,
        "cuda": {"available": True, "manual_seed_all": True, "device_count": 2},
    }


def test_cpu_only_host_records_cuda_as_not_seeded():
    torch = FakeTorch(cuda_available=False)
    record = seed_generators(torch, 7)

    assert torch.manual_seed_calls == [7]
    assert torch.cuda.manual_seed_all_calls == []
    assert record["cuda"] == {
        "available": False,
        "manual_seed_all": False,
        "device_count": 0,
    }


def test_predict_seeds_every_replicate_and_records_it(monkeypatch):
    torch = FakeTorch()
    monkeypatch.setitem(sys.modules, "torch", torch)

    runtime = CellGemmaRuntime()
    runtime.loaded = True
    runtime.model = types.SimpleNamespace(device="cuda:0")
    runtime.controls = {"tahoe": {"genes": ["A"], "cells": [{"expression": [1.0]}]}}

    monkeypatch.setattr(
        runtime_module,
        "build_prompt",
        lambda perturbation, genes, ctrl, baseline: "prompt",
    )
    monkeypatch.setattr(
        runtime_module,
        "reconstruct_expression",
        lambda text, genes, ctrl, baseline, decoder: (
            np.array([1.0], dtype=np.float32),
            np.array([0.5], dtype=np.float32),
        ),
    )
    monkeypatch.setattr(runtime, "_generate", lambda prompt, temperature, max_tokens: "x")
    monkeypatch.setattr(runtime, "_load_decoder", lambda name: (None, {}, {"files": {}}))
    monkeypatch.setattr(runtime, "_control_cell", lambda dataset: (
        ["A"],
        np.array([1.0], dtype=np.float32),
        np.array([1.0], dtype=np.float32),
        0,
    ))
    monkeypatch.setattr(runtime, "_perturbation_text", lambda perturbation: "Drug name: x")

    result = runtime.predict(
        PredictRequest(
            genes=["A"],
            perturbation={"name": "x", "smiles": "C", "dose": 1.0},
            seed=7,
            n_replicates=3,
        )
    )

    generation = result["provenance"]["generation"]
    assert torch.manual_seed_calls == [7, 8, 9]
    assert torch.cuda.manual_seed_all_calls == [7, 8, 9]
    assert generation["seed"] == 7
    assert generation["seed_strategy"].startswith("torch.manual_seed")
    seeding = generation["seeding"]
    assert [entry["replicate"] for entry in seeding] == [0, 1, 2]
    assert [entry["seed"] for entry in seeding] == [7, 8, 9]
    assert all(entry["cuda"]["manual_seed_all"] for entry in seeding)
    assert all(entry["cuda"]["device_count"] == 2 for entry in seeding)
