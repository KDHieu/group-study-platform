import { useState, type FormEvent } from "react"
import { Eye, EyeOff, Loader2 } from "lucide-react"
import axios from "axios"

import { useAuth } from "@/auth/useAuth"
import { Link, useNavigate } from "react-router-dom"
import AuthLayout from "@/components/layout/AuthLayout"

import {
    Alert,
    AlertDescription,
    AlertTitle,
} from "@/components/ui/alert"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

export default function LoginPage() {
    const [email, setEmail] = useState("")
    const [password, setPassword] = useState("")
    const [showPassword, setShowPassword] = useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [isLoading, setIsLoading] =
        useState(false)

    const { login } = useAuth()
    const navigate = useNavigate()

    async function handleSubmit(
        event: FormEvent<HTMLFormElement>,
    ) {
        event.preventDefault()

        if (isLoading) return

        setError(null)
        setIsLoading(true)

        try {
            await login({ email, password })

            navigate("/", { replace: true })

        } catch (error) {
            setError(
                axios.isAxiosError(error)
                    ? error.response?.data?.message
                    ?? "Unable to sign in. Please try again."
                    : "Unable to sign in. Please try again.",
            )
        } finally {
            setIsLoading(false)
        }
    }

    return (
        <AuthLayout
            title="Welcome back"
            description="Sign in to your Group Study account."
        >
            <form
                onSubmit={handleSubmit}
                className="space-y-5"
            >
                {error && (
                    <Alert variant="destructive">
                        <AlertTitle>Login failed</AlertTitle>
                        <AlertDescription>
                            {error}
                        </AlertDescription>
                    </Alert>
                )}

                <div className="space-y-2">
                    <Label htmlFor="email">Email</Label>

                    <Input
                        id="email"
                        type="email"
                        placeholder="you@example.com"
                        value={email}
                        onChange={event =>
                            setEmail(event.target.value)
                        }
                        autoComplete="email"
                        className="h-10"
                        disabled={isLoading}
                        required
                    />
                </div>

                <div className="space-y-2">
                    <Label htmlFor="password">
                        Password
                    </Label>

                    <div className="relative">
                        <Input
                            id="password"
                            type={
                                showPassword
                                    ? "text"
                                    : "password"
                            }
                            placeholder="••••••••"
                            value={password}
                            onChange={event =>
                                setPassword(event.target.value)
                            }
                            autoComplete="current-password"
                            className="h-10 pr-11"
                            disabled={isLoading}
                            required
                        />

                        <Button
                            type="button"
                            variant="ghost"
                            size="icon-sm"
                            className="absolute right-1.5 top-1/2 -translate-y-1/2 text-muted-foreground"
                            aria-label={
                                showPassword
                                    ? "Hide password"
                                    : "Show password"
                            }
                            onClick={() =>
                                setShowPassword(value => !value)
                            }
                        >
                            {showPassword
                                ? <EyeOff />
                                : <Eye />}
                        </Button>
                    </div>
                </div>

                <Button
                    type="submit"
                    size="lg"
                    className="h-10 w-full"
                    disabled={isLoading}
                >
                    {isLoading && (
                        <Loader2 className="animate-spin motion-reduce:animate-none" />
                    )}

                    {isLoading
                        ? "Signing in..."
                        : "Sign in"}
                </Button>

                <p className="text-center text-sm text-muted-foreground">
                    Don't have an account?{" "}

                    <Link
                        to="/register"
                        className="font-medium text-primary hover:underline"
                    >
                        Create account
                    </Link>
                </p>
            </form>
        </AuthLayout>
    )
}
