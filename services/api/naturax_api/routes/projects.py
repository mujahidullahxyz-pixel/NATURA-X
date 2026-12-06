"""Project endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Dataset, PredictionJob, Project, User
from ..schemas import ProjectIn, ProjectOut
from ..serializers import iso

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _out(db: DbSession, project: Project) -> ProjectOut:
    dataset_count = db.scalar(
        select(func.count(Dataset.id)).where(Dataset.project_id == project.id)
    )
    job_count = db.scalar(
        select(func.count(PredictionJob.id)).where(PredictionJob.project_id == project.id)
    )
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        disease_area=project.disease_area,
        created_at=iso(project.created_at),
        dataset_count=int(dataset_count or 0),
        job_count=int(job_count or 0),
    )


@router.get("", response_model=list[ProjectOut])
def list_projects(
    user: User = Depends(get_current_user), db: DbSession = Depends(get_db)
):
    projects = db.scalars(
        select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc())
    ).all()
    return [_out(db, p) for p in projects]


@router.post("", response_model=ProjectOut)
def create_project(
    payload: ProjectIn,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    project = Project(
        user_id=user.id,
        name=payload.name.strip(),
        description=payload.description,
        disease_area=payload.disease_area,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _out(db, project)


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail="Project not found.")
    db.delete(project)
    db.commit()
    return {"status": "deleted"}
