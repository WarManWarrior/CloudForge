import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#0b0f14",
        surface: "#121820",
        "surface-raised": "#171f27",
        ink: "#edf2f4",
        "ink-soft": "#dce5e9",
        muted: "#a0adb5",
        line: "#29343e",
        accent: "#b7f34a",
        "accent-strong": "#8bdc32",
        teal: "#56d3ae",
        amber: "#f5b545",
        danger: "#f07870",
        admin: "#0c1015",
        "admin-panel": "#151b22",
        "admin-line": "#26303b",
        "admin-accent": "#f5a524",
      },
      boxShadow: {
        card: "0 1px 2px rgb(16 20 25 / 4%), 0 16px 40px rgb(16 20 25 / 6%)",
        lift: "0 2px 4px rgb(16 20 25 / 5%), 0 24px 50px rgb(16 20 25 / 10%)",
      },
      fontFamily: {
        sans: ["Inter Variable", "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Cascadia Code", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
