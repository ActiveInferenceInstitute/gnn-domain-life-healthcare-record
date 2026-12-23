using SHA
include("runtime.jl")
runtime = read(joinpath(@__DIR__, "runtime.jl"), String)
backend = bytes2hex(sha256(runtime))
for (index, file) in enumerate(eachline(only(ARGS)))
    program = read(file, String)
    startswith(program, runtime) || error("Runtime differs in " * file)
    trailer = SubString(program, nextind(program, lastindex(runtime)))
    pattern = r"^\nrun_gnn_cases\(JSON.parse\(String\(base64decode\(\"([A-Za-z0-9+/=]+)\"\)\)\), \"([0-9a-f]{64})\", \"([0-9a-f]{64})\"\)\n\z"
    matched = match(pattern, trailer)
    isnothing(matched) && error("Unexpected rendered trailer in " * file)
    payload, source_sha256, backend_sha256 = matched.captures
    backend_sha256 == backend || error("Backend digest mismatch in " * file)
    run_gnn_cases(JSON.parse(String(base64decode(payload))), source_sha256, backend)
    flush(stdout)
    if index % 16 == 0
        println(stderr, "Executed ", index, " batches")
    end
end
