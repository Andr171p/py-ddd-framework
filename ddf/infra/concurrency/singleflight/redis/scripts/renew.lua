-- KEYS[1] = active key
--
-- ARGV[1] = flight id
-- ARGV[2] = lease ttl ms

local current = redis.call("GET", KEYS[1])

if current ~= ARGV[1] then
    return 0
end

return redis.call("PEXPIRE", KEYS[1], ARGV[2])
