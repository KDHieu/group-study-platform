-- GSS-30: Atomic multi-bucket Token Bucket rate limiter.
--
-- KEYS[1]: global token bucket
-- KEYS[2]: identity-specific token bucket
--
-- ARGV[1]: global refill rate (tokens/second)
-- ARGV[2]: global burst capacity
-- ARGV[3]: identity refill rate (tokens/second)
-- ARGV[4]: identity burst capacity
--
-- Returns:
--     0  -> allowed
--     >0 -> rejected; retry delay in milliseconds
--
-- Redis executes the complete script atomically.

local global_rate = tonumber(ARGV[1])
local global_capacity = tonumber(ARGV[2])

local identity_rate = tonumber(ARGV[3])
local identity_capacity = tonumber(ARGV[4])

if not global_rate or global_rate <= 0
    or not global_capacity or global_capacity < 1
    or not identity_rate or identity_rate <= 0
    or not identity_capacity or identity_capacity < 1 then

    return redis.error_reply(
        "Invalid token bucket configuration"
    )
end

-- Use the Redis clock instead of individual gateway clocks.
local redis_time = redis.call("TIME")

local now_ms =
    tonumber(redis_time[1]) * 1000
    + math.floor(tonumber(redis_time[2]) / 1000)

local function refill(key, rate, capacity)

    local state = redis.call(
        "HMGET",
        key,
        "tokens",
        "timestamp"
    )

    local tokens = tonumber(state[1])
    local timestamp = tonumber(state[2])

    if not tokens or not timestamp then
        tokens = capacity
        timestamp = now_ms
    end

    local effective_now = math.max(
        timestamp,
        now_ms
    )

    local elapsed = effective_now - timestamp

    local replenished = math.min(
        capacity,
        tokens + elapsed * rate / 1000
    )

    return replenished, effective_now
end

local global_tokens, global_timestamp = refill(
    KEYS[1],
    global_rate,
    global_capacity
)

local identity_tokens, identity_timestamp = refill(
    KEYS[2],
    identity_rate,
    identity_capacity
)

local function retry_delay(tokens, rate)

    if tokens >= 1 then
        return 0
    end

    return math.ceil(
        (1 - tokens) * 1000 / rate
    )
end

local global_retry = retry_delay(
    global_tokens,
    global_rate
)

local identity_retry = retry_delay(
    identity_tokens,
    identity_rate
)

local required_wait = math.max(
    global_retry,
    identity_retry
)

-- Reject without consuming tokens from either bucket.
if required_wait > 0 then
    return required_wait
end

local function store(
    key,
    tokens,
    timestamp,
    rate,
    capacity
)

    redis.call(
        "HSET",
        key,
        "tokens",
        tostring(tokens),
        "timestamp",
        tostring(timestamp)
    )

    -- An idle bucket can be removed after enough
    -- time has passed for it to become completely full.
    local ttl_ms = math.max(
        1000,
        math.ceil(capacity / rate * 2000)
    )

    redis.call(
        "PEXPIRE",
        key,
        ttl_ms
    )
end

store(
    KEYS[1],
    global_tokens - 1,
    global_timestamp,
    global_rate,
    global_capacity
)

store(
    KEYS[2],
    identity_tokens - 1,
    identity_timestamp,
    identity_rate,
    identity_capacity
)

return 0
