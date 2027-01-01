-- ARGV: revision, value, expires_at (ISO), deadline (Unix ms)
if redis.call("EXISTS", KEYS[1]) == 1 then
    return 0
end

if ARGV[4] ~= "" then
    local now = redis.call("TIME")
    if tonumber(ARGV[4]) <= now[1] * 1000 + math.floor(now[2] / 1000) then
        return -1
    end
end

redis.call("HSET", KEYS[1], "revision", ARGV[1], "value", ARGV[2], "expires_at", ARGV[3])
if ARGV[4] ~= "" then
    redis.call("PEXPIREAT", KEYS[1], ARGV[4])
end
return 1
