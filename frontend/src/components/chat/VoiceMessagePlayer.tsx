import {
    useEffect,
    useRef,
    useState,
} from "react"

import {
    AudioLines,
    Loader2,
    Pause,
    Play,
    RefreshCw,
} from "lucide-react"

import { chatApi } from "@/api/chatApi"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

interface VoiceMessagePlayerProps {
    mediaUrl: string
    durationMs: number | null
}

function formatTime(seconds: number): string {
    if (!Number.isFinite(seconds) || seconds < 0) {
        return "0:00"
    }

    const roundedSeconds = Math.floor(seconds)
    const minutes = Math.floor(roundedSeconds / 60)
    const remainingSeconds = roundedSeconds % 60

    return `${minutes}:${remainingSeconds
        .toString()
        .padStart(2, "0")}`
}

export default function VoiceMessagePlayer({
                                               mediaUrl,
                                               durationMs,
                                           }: VoiceMessagePlayerProps) {
    const audioRef =
        useRef<HTMLAudioElement | null>(null)

    const [audioUrl, setAudioUrl] =
        useState<string | null>(null)

    const [loading, setLoading] =
        useState(true)

    const [error, setError] =
        useState(false)

    const [playing, setPlaying] =
        useState(false)

    const [currentTime, setCurrentTime] =
        useState(0)

    const [retryKey, setRetryKey] =
        useState(0)

    const fallbackDuration =
        durationMs ? durationMs / 1000 : 0

    const [duration, setDuration] =
        useState(fallbackDuration)

    useEffect(() => {
        let objectUrl: string | null = null
        let cancelled = false

        async function loadAudio() {
            try {
                setLoading(true)
                setError(false)
                setAudioUrl(null)
                setPlaying(false)
                setCurrentTime(0)
                setDuration(
                    durationMs ? durationMs / 1000 : 0,
                )

                const blob =
                    await chatApi.getAudioBlob(mediaUrl)

                if (cancelled) {
                    return
                }

                objectUrl =
                    URL.createObjectURL(blob)

                setAudioUrl(objectUrl)

            } catch {
                if (!cancelled) {
                    setError(true)
                }

            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadAudio()

        return () => {
            cancelled = true

            if (objectUrl) {
                URL.revokeObjectURL(objectUrl)
            }
        }
    }, [mediaUrl, durationMs, retryKey])

    async function togglePlayback() {
        const audio = audioRef.current

        if (!audio) {
            return
        }

        if (audio.paused) {
            try {
                await audio.play()
            } catch {
                setError(true)
            }
        } else {
            audio.pause()
        }
    }

    function handleLoadedMetadata() {
        const audio = audioRef.current

        if (
            audio
            && Number.isFinite(audio.duration)
            && audio.duration > 0
        ) {
            setDuration(audio.duration)
        }
    }

    function handleProgressChange(value: number) {
        const audio = audioRef.current

        if (!audio) {
            return
        }

        audio.currentTime = value
        setCurrentTime(value)
    }

    const progress =
        duration > 0
            ? Math.min(
                100,
                Math.max(0, currentTime / duration * 100),
            )
            : 0

    if (loading) {
        return (
            <div className="flex w-60 max-w-full items-center gap-3 py-1">
                <div className="icon-tile icon-tile-primary size-9">
                    <Loader2 className="size-4 animate-spin motion-reduce:animate-none" />
                </div>

                <div className="min-w-0 flex-1 space-y-2">
                    <span className="text-xs text-muted-foreground">
                        Loading voice message...
                    </span>

                    <Skeleton className="h-1.5 w-full" />
                </div>
            </div>
        )
    }

    if (error || !audioUrl) {
        return (
            <div className="flex w-60 max-w-full items-center gap-3">
                <div className="min-w-0 flex-1">
                    <p className="text-xs font-medium text-destructive">
                        Audio unavailable
                    </p>

                    <p className="mt-1 text-[11px] text-muted-foreground">
                        Try loading the message again.
                    </p>
                </div>

                <Button
                    type="button"
                    size="icon-sm"
                    variant="outline"
                    aria-label="Reload voice message"
                    title="Reload voice message"
                    onClick={() =>
                        setRetryKey(value => value + 1)
                    }
                >
                    <RefreshCw />
                </Button>
            </div>
        )
    }

    return (
        <div className="flex w-64 max-w-full min-w-0 items-center gap-3">
            <audio
                ref={audioRef}
                src={audioUrl}
                preload="metadata"
                className="hidden"
                onLoadedMetadata={handleLoadedMetadata}
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                onError={() => setError(true)}
                onTimeUpdate={() => {
                    const audio = audioRef.current

                    if (audio) {
                        setCurrentTime(audio.currentTime)
                    }
                }}
                onEnded={() => {
                    setPlaying(false)
                    setCurrentTime(0)

                    if (audioRef.current) {
                        audioRef.current.currentTime = 0
                    }
                }}
            />

            <Button
                type="button"
                size="icon"
                variant="default"
                className="
                    size-10 shrink-0 rounded-full
                    transition-transform duration-150
                    active:scale-95
                    motion-reduce:transition-none
                "
                aria-label={
                    playing
                        ? "Pause voice message"
                        : "Play voice message"
                }
                title={
                    playing ? "Pause" : "Play"
                }
                onClick={() => void togglePlayback()}
            >
                {playing ? (
                    <Pause className="size-4" />
                ) : (
                    <Play className="ml-0.5 size-4" />
                )}
            </Button>

            <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex items-center gap-1.5">
                    <AudioLines className="size-3.5 shrink-0 text-primary" />

                    <span className="truncate text-[11px] font-medium text-muted-foreground">
                        Voice message
                    </span>
                </div>

                <input
                    type="range"
                    min={0}
                    max={duration > 0 ? duration : 1}
                    step={0.01}
                    value={
                        Math.min(
                            currentTime,
                            duration > 0 ? duration : 1,
                        )
                    }
                    disabled={duration <= 0}
                    aria-label="Voice message playback position"
                    onChange={event =>
                        handleProgressChange(
                            Number(event.target.value),
                        )
                    }
                    style={{
                        background: `linear-gradient(
                            to right,
                            var(--primary) ${progress}%,
                            var(--muted) ${progress}%
                        )`,
                    }}
                    className="
                        block h-1.5 w-full
                        cursor-pointer appearance-none
                        rounded-full accent-primary
                        outline-none
                        focus-visible:ring-2
                        focus-visible:ring-ring
                        disabled:cursor-not-allowed
                        [&::-webkit-slider-thumb]:size-2.5
                        [&::-webkit-slider-thumb]:appearance-none
                        [&::-webkit-slider-thumb]:rounded-full
                        [&::-webkit-slider-thumb]:bg-primary
                        [&::-moz-range-thumb]:size-2.5
                        [&::-moz-range-thumb]:rounded-full
                        [&::-moz-range-thumb]:border-0
                        [&::-moz-range-thumb]:bg-primary
                    "
                />

                <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
                    <span>
                        {formatTime(currentTime)}
                    </span>

                    <span>
                        {formatTime(duration)}
                    </span>
                </div>
            </div>
        </div>
    )
}
