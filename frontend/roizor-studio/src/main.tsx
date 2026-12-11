import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "@fontsource-variable/inter";
import "./styles/tokens.css";
import "./styles/layout.css";
import { initTheme } from "./lib/theme";
import { steadySelectScroll } from "./lib/selectScroll";

// Light or dark: the saved choice, or the system setting until one is picked
initTheme();
// Before any Select mounts: lets a dropdown's list scroll without snapping back
steadySelectScroll();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
