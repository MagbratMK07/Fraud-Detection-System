import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  Filler
);

export function getChartPalette(theme: "dark" | "light") {
  if (theme === "dark") {
    return {
      text: "#A1A1AA",
      grid: "#27272A",
      accent: "#3B82F6",
      legitimate: "#4ADE80",
      review: "#FBBF24",
      block: "#F87171",
      surface: "#111113",
      border: "#27272A",
    };
  }
  return {
    text: "#52525B",
    grid: "#E4E4E7",
    accent: "#2563EB",
    legitimate: "#15803D",
    review: "#B45309",
    block: "#B91C1C",
    surface: "#FFFFFF",
    border: "#E4E4E7",
  };
}
