import {
    CalendarDays,
    CheckCircle2,
    ChevronLeft,
    ChevronRight,
    CircleHelp,
    Flame,
    History,
    Loader2,
    Trophy,
    XCircle,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import { challengeApi } from "@/api/challengeApi"
import { getApiErrorMessage } from "@/api/error"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import type {
    ChallengeHistoryItem,
    ChallengeStreak,
    TodayChallenge,
} from "@/types/challenge"

function formatChallengeDate(value: string): string {
    return new Date(
        `${value}T00:00:00`,
    ).toLocaleDateString([], {
        weekday: "short",
        year: "numeric",
        month: "short",
        day: "numeric",
    })
}

function optionClassName(
    optionKey: string,
    challenge: TodayChallenge,
    selectedOption: string,
): string {
    const base = `
        flex w-full min-w-0 items-center
        gap-3 rounded-lg border p-3.5
        text-left transition-colors duration-150
        focus-visible:ring-2 focus-visible:ring-ring
    `

    if (challenge.completed) {
        if (optionKey === challenge.correctOption) {
            return `${base} border-success/35 bg-success/8`
        }

        if (
            optionKey === challenge.selectedOption
            && challenge.correct === false
        ) {
            return `${base} border-destructive/35 bg-destructive/8`
        }

        return `${base} bg-background`
    }

    if (optionKey === selectedOption) {
        return `${base} border-primary/70 bg-primary/8`
    }

    return `${base} bg-background hover:border-primary/35 hover:bg-muted/50`
}

export default function ChallengesPage() {
    const [challenge, setChallenge] =
        useState<TodayChallenge | null>(null)

    const [streak, setStreak] =
        useState<ChallengeStreak | null>(null)

    const [history, setHistory] =
        useState<ChallengeHistoryItem[]>([])

    const [selectedOption, setSelectedOption] =
        useState("")

    const [historyPage, setHistoryPage] =
        useState(0)

    const [historyTotalPages, setHistoryTotalPages] =
        useState(0)

    const [loading, setLoading] =
        useState(true)

    const [historyLoading, setHistoryLoading] =
        useState(true)

    const [submitting, setSubmitting] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [historyError, setHistoryError] =
        useState<string | null>(null)

    const [retryKey, setRetryKey] =
        useState(0)

    const [historyRefreshKey, setHistoryRefreshKey] =
        useState(0)

    useEffect(() => {
        let cancelled = false

        async function loadOverview() {
            try {
                setLoading(true)
                setError(null)

                const [
                    todayResponse,
                    streakResponse,
                ] = await Promise.all([
                    challengeApi.getToday(),
                    challengeApi.getStreak(),
                ])

                if (cancelled) {
                    return
                }

                setChallenge(todayResponse)
                setStreak(streakResponse)

                setSelectedOption(
                    todayResponse.selectedOption ?? "",
                )

            } catch (requestError) {
                if (!cancelled) {
                    setError(
                        getApiErrorMessage(
                            requestError,
                            "Could not load today's challenge.",
                        ),
                    )
                }

            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadOverview()

        return () => {
            cancelled = true
        }
    }, [retryKey])

    useEffect(() => {
        let cancelled = false

        async function loadHistory() {
            try {
                setHistoryLoading(true)
                setHistoryError(null)

                const response =
                    await challengeApi.getHistory(
                        historyPage,
                        10,
                    )

                if (cancelled) {
                    return
                }

                setHistory(response.content)

                setHistoryTotalPages(
                    response.page.totalPages,
                )

            } catch (requestError) {
                if (!cancelled) {
                    setHistoryError(
                        getApiErrorMessage(
                            requestError,
                            "Could not load challenge history.",
                        ),
                    )
                }

            } finally {
                if (!cancelled) {
                    setHistoryLoading(false)
                }
            }
        }

        void loadHistory()

        return () => {
            cancelled = true
        }
    }, [historyPage, historyRefreshKey])

    async function handleSubmit() {
        if (
            !selectedOption
            || submitting
            || challenge?.completed
        ) {
            return
        }

        try {
            setSubmitting(true)
            setError(null)

            const response =
                await challengeApi.submitToday(
                    selectedOption,
                )

            setChallenge(response)

            setSelectedOption(
                response.selectedOption ?? selectedOption,
            )

            setHistoryPage(0)

            setHistoryRefreshKey(
                value => value + 1,
            )

            try {
                const streakResponse =
                    await challengeApi.getStreak()

                setStreak(streakResponse)

            } catch {
                setStreak(null)

                setError(
                    "Your answer was submitted, but streak information could not be refreshed.",
                )
            }

        } catch (requestError) {
            setError(
                getApiErrorMessage(
                    requestError,
                    "Could not submit your answer.",
                ),
            )

        } finally {
            setSubmitting(false)
        }
    }

    const statistics = [
        {
            label: "Current streak",
            value: streak?.currentStreak,
            suffix: "days",
            icon: Flame,
            iconClass: "icon-tile-streak",
            valueClass: "text-streak",
        },
        {
            label: "Longest streak",
            value: streak?.longestStreak,
            suffix: "days",
            icon: Trophy,
            iconClass: "icon-tile-primary",
            valueClass: "text-foreground",
        },
        {
            label: "Challenges completed",
            value: streak?.completedChallenges,
            suffix: "",
            icon: CheckCircle2,
            iconClass: "icon-tile-success",
            valueClass: "text-success",
        },
    ]

    return (
        <div className="section-enter mx-auto max-w-6xl space-y-6">

            {/* Page heading */}

            <section className="flex flex-wrap items-end justify-between gap-4">
                <div>
                    <h1 className="page-heading">
                        Daily challenge
                    </h1>

                    <p className="page-description">
                        Solve one challenge every day and
                        build a consistent learning habit.
                    </p>
                </div>

                {challenge && (
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        <CalendarDays className="size-4" />

                        {formatChallengeDate(
                            challenge.challengeDate,
                        )}
                    </div>
                )}
            </section>

            {/* Errors */}

            {error && (
                <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/25 bg-destructive/5 px-4 py-3"
                >
                    <p className="text-sm text-destructive">
                        {error}
                    </p>

                    <Button
                        size="sm"
                        variant="outline"
                        disabled={loading || submitting}
                        onClick={() =>
                            setRetryKey(value => value + 1)
                        }
                    >
                        Refresh
                    </Button>
                </div>
            )}

            {/* Statistics */}

            <section className="grid gap-3 sm:grid-cols-3">
                {statistics.map(item => (
                    <Card
                        key={item.label}
                        className="gap-0 py-0"
                    >
                        <CardContent className="flex items-center gap-4 p-4 sm:p-5">
                            <div className={`icon-tile size-11 ${item.iconClass}`}>
                                <item.icon className="size-5" />
                            </div>

                            <div className="min-w-0">
                                <p className="text-xs text-muted-foreground">
                                    {item.label}
                                </p>

                                {loading ? (
                                    <Skeleton className="mt-2 h-7 w-16" />
                                ) : (
                                    <div className="mt-1 flex flex-wrap items-baseline gap-1">
                                        <span
                                            className={`text-2xl font-semibold tracking-tight tabular-nums ${item.valueClass}`}
                                        >
                                            {item.value ?? "—"}
                                        </span>

                                        {item.suffix && item.value !== undefined && (
                                            <span className="text-xs text-muted-foreground">
                                                {item.value === 1
                                                    ? "day"
                                                    : item.suffix}
                                            </span>
                                        )}
                                    </div>
                                )}
                            </div>
                        </CardContent>
                    </Card>
                ))}
            </section>

            {/* Daily question */}

            {loading ? (
                <Card>
                    <CardHeader>
                        <Skeleton className="h-5 w-40" />
                        <Skeleton className="h-4 w-3/4" />
                    </CardHeader>

                    <CardContent className="space-y-3">
                        <Skeleton className="mb-5 h-7 w-full" />

                        {[0, 1, 2, 3].map(index => (
                            <Skeleton
                                key={index}
                                className="h-14 rounded-lg"
                            />
                        ))}
                    </CardContent>
                </Card>
            ) : challenge ? (
                <Card className="gap-5">
                    <CardHeader>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="flex items-center gap-3">
                                <div className="icon-tile icon-tile-primary">
                                    <CircleHelp className="size-5" />
                                </div>

                                <div>
                                    <CardTitle>
                                        Today's question
                                    </CardTitle>

                                    <CardDescription className="mt-1">
                                        One question, one submission per day.
                                    </CardDescription>
                                </div>
                            </div>

                            {challenge.completed ? (
                                <div
                                    className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium ${
                                        challenge.correct
                                            ? "bg-success/10 text-success"
                                            : "bg-destructive/10 text-destructive"
                                    }`}
                                >
                                    {challenge.correct ? (
                                        <CheckCircle2 className="size-3.5" />
                                    ) : (
                                        <XCircle className="size-3.5" />
                                    )}

                                    {challenge.correct
                                        ? "Correct"
                                        : "Incorrect"}
                                </div>
                            ) : (
                                <span className="rounded-md bg-muted px-2.5 py-1.5 text-xs text-muted-foreground">
                                    Not completed
                                </span>
                            )}
                        </div>
                    </CardHeader>

                    <CardContent className="space-y-5">
                        <p className="text-base font-semibold leading-relaxed sm:text-lg">
                            {challenge.question}
                        </p>

                        <div
                            role="group"
                            aria-label="Answer options"
                            className="grid gap-2.5"
                        >
                            {challenge.options.map(option => {
                                const isSelected =
                                    option.key === selectedOption

                                const isCorrect =
                                    challenge.completed
                                    && option.key === challenge.correctOption

                                const isWrong =
                                    challenge.completed
                                    && challenge.correct === false
                                    && option.key === challenge.selectedOption

                                return (
                                    <button
                                        key={option.key}
                                        type="button"
                                        disabled={
                                            challenge.completed
                                            || submitting
                                        }
                                        aria-pressed={isSelected}
                                        onClick={() =>
                                            setSelectedOption(option.key)
                                        }
                                        className={optionClassName(
                                            option.key,
                                            challenge,
                                            selectedOption,
                                        )}
                                    >
                                        <span
                                            className={`flex size-8 shrink-0 items-center justify-center rounded-md text-sm font-semibold ${
                                                isCorrect
                                                    ? "bg-success/15 text-success"
                                                    : isWrong
                                                        ? "bg-destructive/15 text-destructive"
                                                        : isSelected
                                                            ? "bg-primary text-primary-foreground"
                                                            : "bg-muted text-muted-foreground"
                                            }`}
                                        >
                                            {option.key}
                                        </span>

                                        <span className="min-w-0 flex-1 break-words text-sm leading-relaxed">
                                            {option.text}
                                        </span>

                                        {isCorrect ? (
                                            <CheckCircle2 className="size-5 shrink-0 text-success" />
                                        ) : isWrong ? (
                                            <XCircle className="size-5 shrink-0 text-destructive" />
                                        ) : isSelected && !challenge.completed ? (
                                            <span className="size-3 shrink-0 rounded-full border-4 border-primary" />
                                        ) : null}
                                    </button>
                                )
                            })}
                        </div>

                        {!challenge.completed ? (
                            <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                                <p className="text-xs text-muted-foreground">
                                    Your answer cannot be changed after submission.
                                </p>

                                <Button
                                    size="lg"
                                    disabled={
                                        !selectedOption || submitting
                                    }
                                    onClick={() => void handleSubmit()}
                                >
                                    {submitting ? (
                                        <>
                                            <Loader2 className="animate-spin motion-reduce:animate-none" />
                                            Submitting...
                                        </>
                                    ) : (
                                        "Submit answer"
                                    )}
                                </Button>
                            </div>
                        ) : (
                            <div
                                role="status"
                                className={`section-enter rounded-xl border p-4 ${
                                    challenge.correct
                                        ? "border-success/25 bg-success/5"
                                        : "border-destructive/25 bg-destructive/5"
                                }`}
                            >
                                <div className="flex items-start gap-3">
                                    {challenge.correct ? (
                                        <div className="icon-tile icon-tile-success">
                                            <CheckCircle2 className="size-5" />
                                        </div>
                                    ) : (
                                        <div className="icon-tile bg-destructive/10 text-destructive">
                                            <XCircle className="size-5" />
                                        </div>
                                    )}

                                    <div className="min-w-0 space-y-1.5">
                                        <h3 className="text-sm font-semibold">
                                            {challenge.correct
                                                ? "Correct answer!"
                                                : `Correct answer: ${challenge.correctOption}`}
                                        </h3>

                                        <p className="text-sm leading-relaxed text-muted-foreground">
                                            {challenge.explanation}
                                        </p>

                                        <p className="pt-1 text-xs text-muted-foreground">
                                            Today's challenge is complete.
                                        </p>
                                    </div>
                                </div>
                            </div>
                        )}
                    </CardContent>
                </Card>
            ) : (
                <Card>
                    <CardContent className="flex flex-col items-center gap-3 py-10">
                        <CircleHelp className="size-7 text-muted-foreground" />

                        <p className="text-sm text-muted-foreground">
                            Today's challenge is unavailable.
                        </p>

                        <Button
                            variant="outline"
                            onClick={() =>
                                setRetryKey(value => value + 1)
                            }
                        >
                            Try again
                        </Button>
                    </CardContent>
                </Card>
            )}

            {/* Challenge history */}

            <Card>
                <CardHeader>
                    <div className="flex items-center gap-3">
                        <div className="icon-tile icon-tile-info">
                            <History className="size-5" />
                        </div>

                        <div>
                            <CardTitle>
                                Challenge history
                            </CardTitle>

                            <CardDescription className="mt-1">
                                Review your previous answers.
                            </CardDescription>
                        </div>
                    </div>
                </CardHeader>

                <CardContent>
                    {historyLoading ? (
                        <div className="space-y-2.5">
                            {[0, 1, 2].map(index => (
                                <Skeleton
                                    key={index}
                                    className="h-16 rounded-lg"
                                />
                            ))}
                        </div>
                    ) : historyError ? (
                        <div className="space-y-3 py-5 text-center">
                            <p className="text-sm text-destructive">
                                {historyError}
                            </p>

                            <Button
                                variant="outline"
                                size="sm"
                                onClick={() =>
                                    setHistoryRefreshKey(
                                        value => value + 1,
                                    )
                                }
                            >
                                Try again
                            </Button>
                        </div>
                    ) : history.length === 0 ? (
                        <div className="flex flex-col items-center gap-3 py-9 text-center">
                            <div className="icon-tile icon-tile-info size-12">
                                <History className="size-5" />
                            </div>

                            <p className="max-w-sm text-sm text-muted-foreground">
                                Complete your first daily challenge
                                to start building history.
                            </p>
                        </div>
                    ) : (
                        <div className="space-y-2">
                            {history.map(item => (
                                <div
                                    key={item.challengeId}
                                    className="
                                        flex flex-wrap items-center
                                        gap-3 rounded-lg border
                                        bg-background p-3
                                        transition-colors
                                        hover:bg-muted/30
                                        sm:flex-nowrap sm:p-4
                                    "
                                >
                                    <div
                                        className={`icon-tile size-9 ${
                                            item.correct
                                                ? "icon-tile-success"
                                                : "bg-destructive/10 text-destructive"
                                        }`}
                                    >
                                        {item.correct ? (
                                            <CheckCircle2 className="size-4" />
                                        ) : (
                                            <XCircle className="size-4" />
                                        )}
                                    </div>

                                    <div className="min-w-0 flex-1">
                                        <p className="text-xs font-medium text-muted-foreground">
                                            {formatChallengeDate(
                                                item.challengeDate,
                                            )}
                                        </p>

                                        <p className="mt-1 line-clamp-2 text-sm font-medium">
                                            {item.question}
                                        </p>
                                    </div>

                                    <div className="shrink-0 text-xs">
                                        <p className="text-muted-foreground">
                                            Your answer:{" "}

                                            <span className="font-semibold text-foreground">
                                                {item.selectedOption}
                                            </span>
                                        </p>

                                        {!item.correct && (
                                            <p className="mt-1 text-muted-foreground">
                                                Correct:{" "}

                                                <span className="font-semibold text-success">
                                                    {item.correctOption}
                                                </span>
                                            </p>
                                        )}
                                    </div>
                                </div>
                            ))}

                            {historyTotalPages > 1 && (
                                <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                                    <Button
                                        variant="outline"
                                        size="sm"
                                        disabled={historyPage === 0}
                                        onClick={() =>
                                            setHistoryPage(
                                                current => Math.max(0, current - 1),
                                            )
                                        }
                                    >
                                        <ChevronLeft />
                                        Previous
                                    </Button>

                                    <span className="text-xs tabular-nums text-muted-foreground">
                                        Page {historyPage + 1} of {historyTotalPages}
                                    </span>

                                    <Button
                                        variant="outline"
                                        size="sm"
                                        disabled={
                                            historyPage + 1
                                            >= historyTotalPages
                                        }
                                        onClick={() =>
                                            setHistoryPage(current => current + 1)
                                        }
                                    >
                                        Next
                                        <ChevronRight />
                                    </Button>
                                </div>
                            )}
                        </div>
                    )}
                </CardContent>
            </Card>
        </div>
    )
}
