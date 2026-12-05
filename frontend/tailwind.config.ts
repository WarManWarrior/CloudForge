import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#f5f4ef",
        ink: "#17211d",
        muted: "#6d7972",
        line: "#dce2dc",
        forest: "#1d5949",
        mint: "#dceee5",
        amber: "#c07a21",
        danger: "#a43e37",
      },
      boxShadow: {
        card: "0 1px 2px rgb(23 33 29 / 4%), 0 12px 30px rgb(23 33 29 / 5%)",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
