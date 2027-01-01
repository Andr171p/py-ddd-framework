-- ARGV: expected revision
local revision = redis.call("HGET", KEYS[1], "revision")
if not revision then
    return 0
end
if revision ~= ARGV[1] then
    return -1
end
return redis.call("DEL", KEYS[1])
