# starts the server, replays the practice night, stops the server
cd "$(dirname "$0")"
rm -f cache.json
python -m uvicorn main:app --port 3921 --log-level warning > server.log 2>&1 &
pid=$!
curl -s --retry 10 --retry-connrefused --retry-delay 1 http://127.0.0.1:3921/health; echo
python test_night0.py http://127.0.0.1:3921 problem/x/problem_set/Night_Watch_Night_0.json
kill $pid
tail -8 server.log | cut -c1-300
