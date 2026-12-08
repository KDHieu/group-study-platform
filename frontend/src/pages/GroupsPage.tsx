import {
    ArrowRight,
    BookOpen,
    ChevronLeft,
    ChevronRight,
    Globe2,
    Lock,
    Search,
    Users,
    X,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import type { FormEvent } from "react"

import {
    Link,
    useNavigate,
} from "react-router-dom"

import { getApiErrorMessage } from "@/api/error"

import {
    getGroups,
    getMyGroups,
} from "@/api/groups"

import CreateGroupDialog from "@/components/groups/CreateGroupDialog"
import GroupIdentity from "@/components/groups/GroupIdentity"

import { Button } from "@/components/ui/button"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import { Input } from "@/components/ui/input"

import { Skeleton } from "@/components/ui/skeleton"

import type { StudyGroup } from "@/types/group"

type GroupListMode = "DISCOVER" | "MINE"

const PAGE_SIZE = 10

export default function GroupsPage() {
    const navigate = useNavigate()

    const [mode, setMode] =
        useState<GroupListMode>("DISCOVER")

    const [groups, setGroups] =
        useState<StudyGroup[]>([])

    const [search, setSearch] =
        useState("")

    const [query, setQuery] =
        useState("")

    const [page, setPage] =
        useState(0)

    const [totalPages, setTotalPages] =
        useState(0)

    const [totalElements, setTotalElements] =
        useState(0)

    const [loading, setLoading] =
        useState(true)

    const [error, setError] =
        useState<string | null>(null)

    const [retryKey, setRetryKey] =
        useState(0)

    useEffect(() => {
        let cancelled = false

        async function loadGroups() {
            try {
                setLoading(true)
                setError(null)

                const response =
                    mode === "DISCOVER"
                        ? await getGroups(
                            query,
                            page,
                            PAGE_SIZE,
                        )
                        : await getMyGroups(
                            query,
                            page,
                            PAGE_SIZE,
                        )

                if (cancelled) {
                    return
                }

                setGroups(response.content)
                setTotalPages(response.page.totalPages)
                setTotalElements(response.page.totalElements)

            } catch (error) {
                if (cancelled) {
                    return
                }

                setGroups([])
                setTotalPages(0)
                setTotalElements(0)

                setError(
                    getApiErrorMessage(
                        error,
                        "Could not load study groups.",
                    ),
                )

            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadGroups()

        return () => {
            cancelled = true
        }
    }, [mode, query, page, retryKey])

    function changeMode(nextMode: GroupListMode) {
        if (nextMode === mode) {
            return
        }

        setMode(nextMode)
        setPage(0)
    }

    function handleSearch(event: FormEvent<HTMLFormElement>) {
        event.preventDefault()

        setPage(0)
        setQuery(search.trim())
    }

    function clearSearch() {
        setSearch("")
        setQuery("")
        setPage(0)
    }

    function getGroupPath(group: StudyGroup) {
        return mode === "MINE"
            ? `/rooms/${group.id}`
            : `/groups/${group.id}`
    }

    const isDiscover = mode === "DISCOVER"

    const emptyMessage =
        isDiscover
            ? query
                ? "No matching groups found. Private groups require an exact name match."
                : "There are no public groups to discover yet."
            : query
                ? "None of your study groups match this search."
                : "You haven't joined any study groups yet."

    return (
        <div className="section-enter space-y-6">

            {/* Page heading */}

            <section className="flex flex-wrap items-start justify-between gap-4">
                <div>
                    <h1 className="page-heading">
                        Study groups
                    </h1>

                    <p className="page-description">
                        Discover communities, connect with others and study together.
                    </p>
                </div>

                <CreateGroupDialog
                    onCreated={group =>
                        navigate(`/rooms/${group.id}`)
                    }
                />
            </section>

            {/* View selector and search */}

            <Card className="gap-0 py-0">
                <CardContent className="p-3 sm:p-4">
                    <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">

                        <div
                            aria-label="Group list"
                            className="inline-flex w-fit items-center gap-1 rounded-lg bg-muted p-1"
                        >
                            <Button
                                type="button"
                                variant="ghost"
                                aria-pressed={isDiscover}
                                onClick={() => changeMode("DISCOVER")}
                                className={
                                    isDiscover
                                        ? "bg-card text-foreground shadow-sm hover:bg-card"
                                        : "text-muted-foreground"
                                }
                            >
                                <Globe2 />
                                Discover
                            </Button>

                            <Button
                                type="button"
                                variant="ghost"
                                aria-pressed={!isDiscover}
                                onClick={() => changeMode("MINE")}
                                className={
                                    !isDiscover
                                        ? "bg-card text-foreground shadow-sm hover:bg-card"
                                        : "text-muted-foreground"
                                }
                            >
                                <Users />
                                My groups
                            </Button>
                        </div>

                        <form
                            onSubmit={handleSearch}
                            className="flex w-full min-w-0 gap-2 xl:max-w-md"
                        >
                            <div className="relative min-w-0 flex-1">
                                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

                                <Input
                                    value={search}
                                    onChange={event =>
                                        setSearch(event.target.value)
                                    }
                                    aria-label="Search study groups"
                                    placeholder={
                                        isDiscover
                                            ? "Search study groups..."
                                            : "Search my groups..."
                                    }
                                    className="h-9 bg-background pr-9 pl-9"
                                />

                                {search && (
                                    <button
                                        type="button"
                                        onClick={clearSearch}
                                        className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
                                        aria-label="Clear search"
                                    >
                                        <X className="size-3.5" />
                                    </button>
                                )}
                            </div>

                            <Button
                                type="submit"
                                size="lg"
                                className="shrink-0"
                            >
                                Search
                            </Button>
                        </form>
                    </div>
                </CardContent>
            </Card>

            {/* List heading */}

            <section className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-semibold">
                        {isDiscover
                            ? "Discover groups"
                            : "Your groups"}
                    </h2>

                    {!loading && !error && (
                        <span className="text-xs text-muted-foreground">
                            {totalElements}{" "}
                            {totalElements === 1 ? "group" : "groups"}
                            {query ? ` matching "${query}"` : ""}
                        </span>
                    )}
                </div>

                <p className="text-xs leading-relaxed text-muted-foreground">
                    {isDiscover
                        ? "Private groups can only be found by entering their exact name."
                        : "Open the study rooms for groups you belong to."}
                </p>
            </section>

            {/* Error, loading, empty state and results */}

            {error ? (
                <Card className="border-destructive/25">
                    <CardContent
                        role="alert"
                        className="flex flex-col items-center gap-3 py-8 text-center"
                    >
                        <p className="text-sm text-destructive">
                            {error}
                        </p>

                        <Button
                            variant="outline"
                            onClick={() => setRetryKey(value => value + 1)}
                        >
                            Try again
                        </Button>
                    </CardContent>
                </Card>
            ) : loading ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {Array.from({ length: 6 }, (_, index) => (
                        <Card key={index}>
                            <CardHeader>
                                <div className="flex items-center gap-3">
                                    <Skeleton className="size-12 rounded-xl" />

                                    <div className="flex-1 space-y-2">
                                        <Skeleton className="h-4 w-3/4" />
                                        <Skeleton className="h-3 w-1/2" />
                                    </div>
                                </div>
                            </CardHeader>

                            <CardContent className="space-y-3">
                                <Skeleton className="h-4 w-full" />
                                <Skeleton className="h-4 w-2/3" />
                                <Skeleton className="h-8 w-full" />
                            </CardContent>
                        </Card>
                    ))}
                </div>
            ) : groups.length === 0 ? (
                <Card>
                    <CardContent className="flex flex-col items-center gap-4 py-14 text-center">
                        <div className="icon-tile icon-tile-primary size-14">
                            <Users className="size-7" />
                        </div>

                        <div>
                            <h3 className="font-semibold">
                                No groups found
                            </h3>

                            <p className="mt-2 max-w-md text-sm text-muted-foreground">
                                {emptyMessage}
                            </p>
                        </div>

                        {query ? (
                            <Button
                                variant="outline"
                                onClick={clearSearch}
                            >
                                Clear search
                            </Button>
                        ) : !isDiscover ? (
                            <Button
                                onClick={() => changeMode("DISCOVER")}
                            >
                                Discover groups
                                <ArrowRight />
                            </Button>
                        ) : null}
                    </CardContent>
                </Card>
            ) : (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {groups.map(group => (
                        <Card
                            key={group.id}
                            className="surface-interactive flex h-full min-w-0 flex-col gap-4"
                        >
                            <CardHeader className="space-y-3">
                                <div className="flex items-start justify-between gap-3">
                                    <GroupIdentity
                                        id={group.id}
                                        name={group.name}
                                        size="lg"
                                    />

                                    {group.visibility === "PRIVATE" ? (
                                        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-muted px-2 py-1 text-xs text-muted-foreground">
                                            <Lock className="size-3" />
                                            Private
                                        </span>
                                    ) : (
                                        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-success/10 px-2 py-1 text-xs text-success">
                                            <Globe2 className="size-3" />
                                            Public
                                        </span>
                                    )}
                                </div>

                                <div className="min-w-0">
                                    <CardTitle className="text-base">
                                        <Link
                                            to={getGroupPath(group)}
                                            title={group.name}
                                            className="block truncate hover:text-primary"
                                        >
                                            {group.name}
                                        </Link>
                                    </CardTitle>

                                    <CardDescription className="mt-1 truncate">
                                        Created by {group.ownerUsername}
                                    </CardDescription>
                                </div>
                            </CardHeader>

                            <CardContent className="flex flex-1 flex-col gap-4">
                                <p className="min-h-10 line-clamp-2 break-words text-sm leading-relaxed text-muted-foreground">
                                    {group.description?.trim()
                                        || "No description provided."}
                                </p>

                                <div className="mt-auto border-t pt-3">
                                    <Button
                                        render={
                                            <Link to={getGroupPath(group)} />
                                        }
                                        variant={
                                            isDiscover
                                                ? "outline"
                                                : "secondary"
                                        }
                                        className="w-full justify-between"
                                    >
                                        <span className="flex items-center gap-2">
                                            {isDiscover ? (
                                                <Users />
                                            ) : (
                                                <BookOpen />
                                            )}

                                            {isDiscover
                                                ? "View group"
                                                : "Open study room"}
                                        </span>

                                        <ArrowRight />
                                    </Button>
                                </div>
                            </CardContent>
                        </Card>
                    ))}
                </div>
            )}

            {/* Pagination */}

            {totalPages > 1 && !error && (
                <div className="flex flex-wrap items-center justify-center gap-3 border-t pt-5">
                    <Button
                        variant="outline"
                        disabled={page === 0 || loading}
                        onClick={() => setPage(current => current - 1)}
                    >
                        <ChevronLeft />
                        Previous
                    </Button>

                    <span className="min-w-24 text-center text-xs text-muted-foreground tabular-nums">
                        Page {page + 1} of {totalPages}
                    </span>

                    <Button
                        variant="outline"
                        disabled={page + 1 >= totalPages || loading}
                        onClick={() => setPage(current => current + 1)}
                    >
                        Next
                        <ChevronRight />
                    </Button>
                </div>
            )}
        </div>
    )
}
