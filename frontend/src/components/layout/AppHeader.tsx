import { useState } from "react"

import {
    Moon,
    Sun,
} from "lucide-react"

import { useLocation } from "react-router-dom"

import { mainNavigation } from "@/config/navigation"

import { Button } from "@/components/ui/button"

import { Separator } from "@/components/ui/separator"

import {
    SidebarTrigger,
} from "@/components/ui/sidebar"

const THEME_STORAGE_KEY =
    "group-study-theme"

export default function AppHeader() {

    const location = useLocation()

    const [dark, setDark] = useState(
        () => document.documentElement
            .classList.contains("dark"),
    )

    const currentPage = mainNavigation.find(
        item =>
            item.path === "/"

                ? location.pathname === "/"

                : location.pathname === item.path
                || location.pathname.startsWith(
                    `${item.path}/`,
                ),
    )

    function toggleTheme() {

        const nextDark = !dark

        document.documentElement
            .classList.toggle(
            "dark",
            nextDark,
        )

        try {

            localStorage.setItem(
                THEME_STORAGE_KEY,

                nextDark
                    ? "dark"
                    : "light",
            )

        } catch {

            // Theme still works without persistence.
        }

        setDark(nextDark)
    }

    return (

        <header className="
            flex h-14 shrink-0 items-center
            justify-between gap-4 border-b
            bg-card px-4 sm:px-6
        ">

            <div className="
                flex min-w-0 items-center gap-3
            ">

                <SidebarTrigger className="
                    text-muted-foreground
                    hover:text-foreground
                " />

                <Separator
                    orientation="vertical"
                    className="h-5"
                />

                <div className="
                    flex min-w-0 items-center gap-2
                ">

                    {currentPage && (

                        <currentPage.icon className="
                            size-4 shrink-0
                            text-muted-foreground
                        " />

                    )}

                    <span className="
                        truncate text-sm font-medium
                    ">

                        {currentPage?.title
                            ?? "Group Study"}

                    </span>

                </div>

            </div>

            <div className="
                flex shrink-0 items-center gap-2
            ">

                <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={toggleTheme}
                    aria-label={
                        dark
                            ? "Switch to light mode"
                            : "Switch to dark mode"
                    }
                    title={
                        dark
                            ? "Light mode"
                            : "Dark mode"
                    }
                    className="
                        rounded-lg
                        text-muted-foreground
                        hover:text-foreground
                    "
                >

                    {dark ? (

                        <Sun className="size-4" />

                    ) : (

                        <Moon className="size-4" />

                    )}

                </Button>

            </div>

        </header>
    )
}
