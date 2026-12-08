import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"

import App from "./App.tsx"
import "./index.css"

import { AuthProvider } from "@/auth/AuthContext"

const THEME_STORAGE_KEY = "group-study-theme"

function initializeTheme() {

    let savedTheme: string | null = null

    try {

        savedTheme =
            localStorage.getItem(
                THEME_STORAGE_KEY,
            )

    } catch {

        // Storage may be unavailable.
    }

    const preferredDark =
        window.matchMedia(
            "(prefers-color-scheme: dark)",
        ).matches

    const useDark =
        savedTheme === "dark"
        || (
            savedTheme !== "light"
            && preferredDark
        )

    document.documentElement.classList.toggle(
        "dark",
        useDark,
    )
}

initializeTheme()

createRoot(
    document.getElementById("root")!,
).render(
    <StrictMode>
        <BrowserRouter>
            <AuthProvider>
                <App />
            </AuthProvider>
        </BrowserRouter>
    </StrictMode>,
)
