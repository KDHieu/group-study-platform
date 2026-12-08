import { useState, type FormEvent } from "react"
import { Eye, EyeOff, Loader2 } from "lucide-react"
import axios from "axios"
import { Link, useNavigate } from "react-router-dom"

import { authApi } from "@/api/authApi"
import AuthLayout from "@/components/layout/AuthLayout"

import {
    Alert,
    AlertDescription,
    AlertTitle,
} from "@/components/ui/alert"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

export default function RegisterPage() {
    const navigate = useNavigate()

    const [username, setUsername] = useState("")
    const [email, setEmail] = useState("")
    const [password, setPassword] = useState("")
    const [showPassword, setShowPassword] = useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [isLoading, setIsLoading] =
        useState(false)

    async function handleSubmit(
        event: FormEvent<HTMLFormElement>,
    ) {
        event.preventDefault()

        if (isLoading) return

        setError(null)
        setIsLoading(true)

        try {
            await authApi.register({
                username,
                email,
                password,
            })

            navigate("/login", {
                replace: true,
            })

        } catch (error) {
            setError(
                axios.isAxiosError(error)
                    ? error.response?.data?.message
                    ?? "Unable to create account. Please try again."
                    : "Unable to create account. Please try again.",
            )
        } finally {
            setIsLoading(false)
        }
    }

    return (
        <AuthLayout
            title="Create an account"
            description="Join your learning community."
        >
            <form
                onSubmit={handleSubmit}
                className="space-y-5"
            >
                {error && (
                    <Alert variant="destructive">
                        <AlertTitle>
                            Registration failed
                        </AlertTitle>

                        <AlertDescription>
                            {error}
                        </AlertDescription>
                    </Alert>
                )}

                <div className="space-y-2">
                    <Label htmlFor="username">
                        Username
                    </Label>

                    <Input
                        id="username"
                        value={username}
                        onChange={event =>
                            setUsername(event.target.value)
                        }
                        placeholder="Choose a username"
                        autoComplete="username"
                        minLength={3}
                        maxLength={50}
                        className="h-10"
                        disabled={isLoading}
                        required
                    />
                </div>

                <div className="space-y-2">
                    <Label htmlFor="email">Email</Label>

                    <Input
                        id="email"
                        type="email"
                        value={email}
                        onChange={event =>
                            setEmail(event.target.value)
                        }
                        placeholder="you@example.com"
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
                            value={password}
                            onChange={event =>
                                setPassword(event.target.value)
                            }
                            placeholder="••••••••"
                            autoComplete="new-password"
                            minLength={8}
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

                    <p className="text-xs text-muted-foreground">
                        Use at least 8 characters.
                    </p>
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
                        ? "Creating account..."
                        : "Create account"}
                </Button>

                <p className="text-center text-sm text-muted-foreground">
                    Already have an account?{" "}

                    <Link
                        to="/login"
                        className="font-medium text-primary hover:underline"
                    >
                        Sign in
                    </Link>
                </p>
            </form>
        </AuthLayout>
    )
}
