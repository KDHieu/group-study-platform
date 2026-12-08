const groupPalettes = [
    "bg-primary/12 text-primary",
    "bg-sky-500/12 text-sky-700 dark:text-sky-300",
    "bg-teal-500/12 text-teal-700 dark:text-teal-300",
    "bg-amber-500/12 text-amber-700 dark:text-amber-300",
    "bg-rose-500/12 text-rose-700 dark:text-rose-300",
    "bg-violet-500/12 text-violet-700 dark:text-violet-300",
]

interface GroupIdentityProps {
    id: string
    name: string
    size?: "sm" | "md" | "lg"
}

function getInitials(name: string): string {
    const words = name.trim().split(/\s+/).filter(Boolean)

    if (words.length === 0) {
        return "GS"
    }

    if (words.length === 1) {
        return Array.from(words[0])
            .slice(0, 2)
            .join("")
            .toUpperCase()
    }

    return (
        Array.from(words[0])[0]
        + Array.from(words[1])[0]
    ).toUpperCase()
}

function getPalette(id: string): string {
    let hash = 0

    for (let index = 0; index < id.length; index++) {
        hash = (
            Math.imul(31, hash)
            + id.charCodeAt(index)
        ) >>> 0
    }

    return groupPalettes[
    hash % groupPalettes.length
        ]
}

const sizes = {
    sm: "size-8 rounded-md text-xs",
    md: "size-10 rounded-lg text-sm",
    lg: "size-12 rounded-xl text-base",
}

export default function GroupIdentity({
                                          id,
                                          name,
                                          size = "md",
                                      }: GroupIdentityProps) {
    return (
        <div
            aria-hidden="true"
            className={`
                flex shrink-0 select-none
                items-center justify-center
                font-semibold tracking-tight
                ${sizes[size]}
                ${getPalette(id)}
            `}
        >
            {getInitials(name)}
        </div>
    )
}
