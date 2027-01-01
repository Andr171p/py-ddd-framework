-- KEYS[1] = active key
--
-- ARGV[1] = candidate flight id
-- ARGV[2] = lease ttl ms
--
-- Return:
--   {1, flight_id} leader
--   {0, flight_id} follower

local active = redis.call("GET", KEYS[1])

if active then
    return {0, active}
end

redis.call("SET", KEYS[1], ARGV[1], "PX", ARGV[2])

return {1, ARGV[1]}
