import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#070d12",
          900: "#0b141b",
          850: "#101c25",
          800: "#14232e",
          700: "#1d3341",
        },
        accent: {
          400: "#4be3a4",
          500: "#22c78a",
          600: "#15a272",
        },
        signal: {
          up: "#f2a65a",
          down: "#5aa9f2",
          warn: "#f2c14e",
          danger: "#ef6f6c",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      boxShadow: {
        panel: "0 1px 0 rgba(255,255,255,0.03) inset, 0 20px 40px -30px rgba(0,0,0,0.9)",
      },
    },
  },
  plugins: [],
};

export default config;
