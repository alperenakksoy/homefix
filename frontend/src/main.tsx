import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import ArchitecturePage from "./components/ArchitecturePage";
import "./styles.css";

// Two pages, one bundle: /architecture is the live pipeline view (opened in its own tab
// from the app), everything else is the app. Vite's dev server serves index.html for both.
const page = window.location.pathname.startsWith("/architecture") ? <ArchitecturePage /> : <App />;

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode>{page}</React.StrictMode>);
