-- KEYS[1] = active key
-- KEYS[2] = result key
--
-- ARGV[1] = expected flight id

local status = redis.call("HGET", KEYS[2], "status")

if status then
    local value = redis.call("HGET", KEYS[2], "value")

    return {1, status, value or ""}
end

local active = redis.call("GET", KEYS[1])

if active == ARGV[1] then
    return {0}
end

return {-1}
