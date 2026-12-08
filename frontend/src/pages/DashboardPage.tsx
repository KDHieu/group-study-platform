import {
    ArrowRight,
    BookOpen,
    CheckCircle2,
    Flame,
    Globe2,
    Lock,
    RefreshCw,
    Trophy,
    UserRound,
    Users,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import { Link } from "react-router-dom"

import { useAuth } from "@/auth/useAuth"
import { getMyGroups } from "@/api/groups"
import { getFriends } from "@/api/friendsApi"
import { challengeApi } from "@/api/challengeApi"

import GroupIdentity from "@/components/groups/GroupIdentity"

import { Button } from "@/components/ui/button"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import { Skeleton } from "@/components/ui/skeleton"

import type { StudyGroup } from "@/types/group"

import type {
    ChallengeStreak,
    TodayChallenge,
} from "@/types/challenge"

interface DashboardData {
    groups: StudyGroup[] | null
    groupCount: number | null
    friendCount: number | null
    streak: ChallengeStreak | null
    challenge: TodayChallenge | null
}

const initialData: DashboardData = {
    groups: null,
    groupCount: null,
    friendCount: null,
    streak: null,
    challenge: null,
}

export default function DashboardPage() {
    const { user } = useAuth()

    const [data, setData] =
        useState<DashboardData>(initialData)

    const [loading, setLoading] =
        useState(true)

    const [error, setError] =
        useState(false)

    const [refreshKey, setRefreshKey] =
        useState(0)

    useEffect(() => {
        let cancelled = false

        async function loadDashboard() {
            setLoading(true)
            setError(false)

            const [
                groupsResult,
                friendsResult,
                streakResult,
                challengeResult,
            ] = await Promise.allSettled([
                getMyGroups("", 0, 5),
                getFriends(),
                challengeApi.getStreak(),
                challengeApi.getToday(),
            ])

            if (cancelled) {
                return
            }

            setData({
                groups:
                    groupsResult.status === "fulfilled"
                        ? groupsResult.value.content
                        : null,

                groupCount:
                    groupsResult.status === "fulfilled"
                        ? groupsResult.value.page.totalElements
                        : null,

                friendCount:
                    friendsResult.status === "fulfilled"
                        ? friendsResult.value.length
                        : null,

                streak:
                    streakResult.status === "fulfilled"
                        ? streakResult.value
                        : null,

                challenge:
                    challengeResult.status === "fulfilled"
                        ? challengeResult.value
                        : null,
            })

            setError(
                [
                    groupsResult,
                    friendsResult,
                    streakResult,
                    challengeResult,
                ].some(result => result.status === "rejected"),
            )

            setLoading(false)
        }

        void loadDashboard()

        return () => {
            cancelled = true
        }
    }, [refreshKey])

    const overview = [
        {
            label: "Study groups",
            value: data.groupCount,
            icon: Users,
            iconClass: "icon-tile-primary",
            path: "/groups",
        },
        {
            label: "Friends",
            value: data.friendCount,
            icon: UserRound,
            iconClass: "icon-tile-info",
            path: "/friends",
        },
        {
            label: "Study streak",
            value: data.streak
                ? `${data.streak.currentStreak} ${
                    data.streak.currentStreak === 1
                        ? "day"
                        : "days"
                }`
                : null,
            icon: Flame,
            iconClass: "icon-tile-streak",
            path: "/challenges",
        },
        {
            label: "Challenges completed",
            value: data.streak?.completedChallenges ?? null,
            icon: Trophy,
            iconClass: "icon-tile-success",
            path: "/challenges",
        },
    ]

    const completed =
        data.challenge?.completed === true

    return (
        <div className="section-enter space-y-7">

            {/* Page heading */}

            <section className="flex flex-wrap items-start justify-between gap-4">
                <div>
                    <h1 className="page-heading">
                        Welcome back, {user?.username ?? "there"}
                    </h1>

                    <p className="page-description">
                        Here's an overview of your learning activity.
                    </p>
                </div>

                <Button
                    variant="outline"
                    size="icon"
                    disabled={loading}
                    onClick={() => setRefreshKey(value => value + 1)}
                    title="Refresh dashboard"
                    aria-label="Refresh dashboard"
                >
                    <RefreshCw
                        className={
                            loading
                                ? "size-4 animate-spin motion-reduce:animate-none"
                                : "size-4"
                        }
                    />
                </Button>
            </section>

            {error && (
                <div
                    role="alert"
                    className="
                        flex flex-wrap items-center
                        justify-between gap-3 rounded-lg
                        border border-warning/25
                        bg-warning/5 px-4 py-3 text-sm
                    "
                >
                    <span className="text-muted-foreground">
                        Some dashboard information could not be loaded.
                    </span>

                    <Button
                        variant="outline"
                        size="sm"
                        disabled={loading}
                        onClick={() => setRefreshKey(value => value + 1)}
                    >
                        Try again
                    </Button>
                </div>
            )}

            {/* Real statistics */}

            <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {overview.map(item => (
                    <Link
                        key={item.label}
                        to={item.path}
                        className="block rounded-xl focus-visible:ring-2 focus-visible:ring-ring"
                    >
                        <Card className="surface-interactive h-full gap-3 py-4">
                            <CardContent className="space-y-4 px-4">
                                <div className="flex items-center justify-between">
                                    <div className={`icon-tile ${item.iconClass}`}>
                                        <item.icon className="size-5" />
                                    </div>

                                    <ArrowRight className="size-4 text-muted-foreground" />
                                </div>

                                <div>
                                    {loading ? (
                                        <Skeleton className="mb-2 h-8 w-20" />
                                    ) : (
                                        <div className="text-2xl font-semibold tracking-tight tabular-nums">
                                            {item.value ?? "—"}
                                        </div>
                                    )}

                                    <p className="mt-1 text-sm text-muted-foreground">
                                        {item.label}
                                    </p>
                                </div>
                            </CardContent>
                        </Card>
                    </Link>
                ))}
            </section>

            {/* Study workspace and daily challenge */}

            <section className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_320px] xl:grid-cols-[minmax(0,1fr)_360px]">

                <div className="min-w-0 space-y-3">
                    <div className="flex items-center justify-between gap-3">
                        <div>
                            <h2 className="text-base font-semibold">
                                Your study groups
                            </h2>

                            <p className="mt-1 text-xs text-muted-foreground">
                                Continue studying with your groups.
                            </p>
                        </div>

                        <Button
                            variant="ghost"
                            size="sm"
                            className="shrink-0 text-primary"
                            render={<Link to="/groups" />}
                        >
                            View all
                            <ArrowRight />
                        </Button>
                    </div>

                    {loading ? (
                        <div className="space-y-3">
                            {[0, 1, 2].map(index => (
                                <Skeleton
                                    key={index}
                                    className="h-[82px] w-full rounded-xl"
                                />
                            ))}
                        </div>
                    ) : data.groups === null ? (
                        <Card>
                            <CardContent className="py-8 text-center text-sm text-muted-foreground">
                                Unable to load your groups.
                            </CardContent>
                        </Card>
                    ) : data.groups.length === 0 ? (
                        <Card>
                            <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
                                <div className="icon-tile icon-tile-primary size-12">
                                    <Users className="size-6" />
                                </div>

                                <div>
                                    <h3 className="font-medium">
                                        No study groups yet
                                    </h3>

                                    <p className="mt-1 text-sm text-muted-foreground">
                                        Join or create your first study group.
                                    </p>
                                </div>

                                <Button render={<Link to="/groups" />}>
                                    Browse groups
                                    <ArrowRight />
                                </Button>
                            </CardContent>
                        </Card>
                    ) : (
                        <div className="space-y-2.5">
                            {data.groups.map(group => (
                                <Card
                                    key={group.id}
                                    className="surface-interactive gap-0 py-0"
                                >
                                    <CardContent className="flex flex-wrap items-center gap-3 p-3.5 sm:flex-nowrap">
                                        <GroupIdentity
                                            id={group.id}
                                            name={group.name}
                                            size="lg"
                                        />

                                        <div className="min-w-0 flex-1">
                                            <Link
                                                to={`/groups/${group.id}`}
                                                className="block truncate text-sm font-semibold hover:text-primary"
                                            >
                                                {group.name}
                                            </Link>

                                            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                                                {group.visibility === "PRIVATE" ? (
                                                    <span className="inline-flex items-center gap-1">
                                                        <Lock className="size-3" />
                                                        Private
                                                    </span>
                                                ) : (
                                                    <span className="inline-flex items-center gap-1">
                                                        <Globe2 className="size-3" />
                                                        Public
                                                    </span>
                                                )}

                                                <span aria-hidden="true">·</span>

                                                <span className="truncate">
                                                    {group.ownerUsername}
                                                </span>
                                            </div>
                                        </div>

                                        <Button
                                            variant="secondary"
                                            className="shrink-0"
                                            render={
                                                <Link to={`/rooms/${group.id}`} />
                                            }
                                        >
                                            <BookOpen />
                                            Open room
                                        </Button>
                                    </CardContent>
                                </Card>
                            ))}
                        </div>
                    )}
                </div>

                {/* Learning panel */}

                <div className="space-y-3">
                    <div>
                        <h2 className="text-base font-semibold">
                            Learning activity
                        </h2>

                        <p className="mt-1 text-xs text-muted-foreground">
                            Your daily challenge and streak.
                        </p>
                    </div>

                    <Card className="gap-4">
                        <CardHeader>
                            <div className="flex items-center gap-3">
                                <div className="icon-tile icon-tile-streak">
                                    <Flame className="size-5" />
                                </div>

                                <div>
                                    <CardTitle>
                                        Daily challenge
                                    </CardTitle>

                                    <CardDescription>
                                        Today's learning activity
                                    </CardDescription>
                                </div>
                            </div>
                        </CardHeader>

                        <CardContent className="space-y-4">
                            <div className="rounded-lg border border-streak/20 bg-streak/5 p-4">
                                {loading ? (
                                    <Skeleton className="h-8 w-24" />
                                ) : (
                                    <div className="flex items-baseline gap-1.5">
                                        <span className="text-3xl font-semibold tracking-tight text-streak tabular-nums">
                                            {data.streak?.currentStreak ?? "—"}
                                        </span>

                                        <span className="text-sm font-medium text-streak">
                                            {data.streak?.currentStreak === 1
                                                ? "day"
                                                : "days"}
                                        </span>
                                    </div>
                                )}

                                <p className="mt-1 text-xs text-muted-foreground">
                                    Current streak
                                </p>

                                <div className="mt-3 border-t border-streak/15 pt-3 text-xs text-muted-foreground">
                                    Longest streak:{" "}
                                    <span className="font-medium text-foreground">
                                        {data.streak?.longestStreak ?? "—"}
                                        {" "}days
                                    </span>
                                </div>
                            </div>

                            {loading ? (
                                <div className="space-y-2">
                                    <Skeleton className="h-4 w-full" />
                                    <Skeleton className="h-4 w-3/4" />
                                </div>
                            ) : completed ? (
                                <div className="flex items-center gap-2 rounded-lg bg-success/10 p-3 text-sm text-success">
                                    <CheckCircle2 className="size-4 shrink-0" />

                                    Today's challenge is complete.
                                </div>
                            ) : data.challenge ? (
                                <div>
                                    <p className="text-xs font-medium text-muted-foreground">
                                        Today's question
                                    </p>

                                    <p className="mt-2 line-clamp-3 text-sm leading-relaxed">
                                        {data.challenge.question}
                                    </p>
                                </div>
                            ) : (
                                <p className="text-sm text-muted-foreground">
                                    Challenge information is unavailable.
                                </p>
                            )}

                            <Button
                                className="w-full"
                                variant={completed ? "secondary" : "default"}
                                render={<Link to="/challenges" />}
                            >
                                {completed
                                    ? "View challenge"
                                    : "Start challenge"}

                                <ArrowRight />
                            </Button>
                        </CardContent>
                    </Card>
                </div>
            </section>

            {/* Secondary navigation */}

            <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card px-4 py-4 sm:px-5">
                <div className="flex items-center gap-3">
                    <div className="icon-tile icon-tile-primary">
                        <Users className="size-5" />
                    </div>

                    <div>
                        <h2 className="text-sm font-semibold">
                            Discover study groups
                        </h2>

                        <p className="mt-1 text-xs text-muted-foreground">
                            Find a community that shares your interests.
                        </p>
                    </div>
                </div>

                <Button
                    variant="outline"
                    render={<Link to="/groups" />}
                >
                    Browse groups
                    <ArrowRight />
                </Button>
            </section>
        </div>
    )
}
