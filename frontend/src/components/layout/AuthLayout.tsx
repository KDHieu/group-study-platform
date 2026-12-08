import {
    BookOpen,
    Moon,
    Sun,
    Trophy,
    Users,
} from "lucide-react"
import { useState, type ReactNode } from "react"
import { Button } from "@/components/ui/button"

interface AuthLayoutProps {
    title: string
    description: string
    children: ReactNode
}

const logoUrl =
    `${import.meta.env.BASE_URL}group-study-logo.png`

const features = [
    {
        title: "Study groups",
        description: "Find your learning community.",
        icon: Users,
    },
    {
        title: "Study rooms",
        description: "Chat and collaborate in real time.",
        icon: BookOpen,
    },
    {
        title: "Daily challenges",
        description: "Build a consistent study habit.",
        icon: Trophy,
    },
]

function Brand() {
    return (
        <div className="flex items-center gap-3">
            <img
                src={logoUrl}
                alt="Group Study logo"
                width={44}
                height={44}
                className="size-11 object-contain"
            />

            <span className="text-xl font-semibold tracking-tight">
                Group Study
            </span>
        </div>
    )
}

export default function AuthLayout({
                                       title,
                                       description,
                                       children,
                                   }: AuthLayoutProps) {
    const [dark, setDark] = useState(
        () => document.documentElement
            .classList.contains("dark"),
    )

    function toggleTheme() {
        const next = !dark

        document.documentElement.classList.toggle(
            "dark",
            next,
        )

        try {
            localStorage.setItem(
                "group-study-theme",
                next ? "dark" : "light",
            )
        } catch {
            // Theme remains usable without storage.
        }

        setDark(next)
    }

    return (
        <main className="grid min-h-svh bg-card lg:grid-cols-[minmax(320px,0.85fr)_1.15fr]">
            <aside className="
                hidden min-h-svh flex-col
                justify-between border-r
                bg-accent/50 p-10
                lg:flex xl:p-14
            ">
                <Brand />

                <div className="max-w-md space-y-9">
                    <div>
                        <h2 className="text-4xl font-semibold leading-tight tracking-tight">
                            Study together.
                            <br />
                            Learn better.
                        </h2>

                        <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
                            A shared workspace for learning,
                            communication and collaboration.
                        </p>
                    </div>

                    <div className="space-y-6">
                        {features.map(feature => (
                            <div
                                key={feature.title}
                                className="flex items-center gap-4"
                            >
                                <div className="icon-tile icon-tile-primary">
                                    <feature.icon className="size-5" />
                                </div>

                                <div>
                                    <p className="text-sm font-semibold">
                                        {feature.title}
                                    </p>

                                    <p className="mt-1 text-xs text-muted-foreground">
                                        {feature.description}
                                    </p>
                                </div>
                            </div>
                        ))}
                    </div>
                </div>

                <p className="text-xs text-muted-foreground">
                    Group Study Platform
                </p>
            </aside>

            <section className="relative flex min-h-svh items-center justify-center px-6 py-20 sm:px-10">
                <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="absolute right-5 top-5 text-muted-foreground"
                    aria-label={
                        dark
                            ? "Switch to light mode"
                            : "Switch to dark mode"
                    }
                    onClick={toggleTheme}
                >
                    {dark ? <Sun /> : <Moon />}
                </Button>

                <div className="section-enter w-full max-w-sm">
                    <div className="mb-8 lg:hidden">
                        <Brand />
                    </div>

                    <div className="mb-8">
                        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                            {title}
                        </h1>

                        <p className="mt-2 text-sm text-muted-foreground">
                            {description}
                        </p>
                    </div>

                    {children}
                </div>
            </section>
        </main>
    )
}
