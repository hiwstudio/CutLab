import { loadFont as loadMont } from "@remotion/google-fonts/Montserrat";
import { loadFont as loadSerif } from "@remotion/google-fonts/DMSerifDisplay";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";

export const sans = loadMont("normal", { weights: ["600", "800", "900"], subsets: ["latin"] }).fontFamily;
export const serif = loadSerif("normal", { weights: ["400"], subsets: ["latin"] }).fontFamily;
export const mono = loadMono("normal", { weights: ["500", "700"], subsets: ["latin"] }).fontFamily;

// Default editorial palette; a plan overrides any key with THEME = {"accent": "#..."}.
export const DEFAULT_THEME = {
  ink: "#121614",
  ink2: "#202a24",
  paper: "#f1eddf",
  muted: "#73776d",
  green: "#8fb47a",
  accent: "#e66d46",
};
export type Theme = typeof DEFAULT_THEME;
