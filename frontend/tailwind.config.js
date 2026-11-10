/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#17243b",
        accent: "#6658e8",
        canvas: "#f5f7fb",
      },
      boxShadow: {
        card: "0 16px 45px rgba(32, 45, 80, 0.07)",
      },
    },
  },
  plugins: [],
};
