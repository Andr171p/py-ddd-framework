-- KEYS[1] = active key
-- KEYS[2] = result key
--
-- ARGV[1] = flight id
-- ARGV[2] = result status
-- ARGV[3] = serialized result
-- ARGV[4] = result ttl ms
-- ARGV[5] = notification channel

local current = redis.call("GET", KEYS[1])

if current ~= ARGV[1] then
    return 0
end

redis.call("HSET", KEYS[2], "status", ARGV[2], "value", ARGV[3])

redis.call("PEXPIRE", KEYS[2], ARGV[4])

redis.call("DEL", KEYS[1])

if ARGV[5] ~= "" then
    redis.call("PUBLISH", ARGV[5], ARGV[1])
end

return 1
