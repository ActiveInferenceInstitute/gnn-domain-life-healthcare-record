# Deterministic FHIR field reconstruction generated from GNN. Uses only Julia stdlib.
using Base64, SHA

function reconstruct()
    tokens = Dict{String,String}()
    children = Dict{String,Vector{String}}()
    labels = Dict{String,String}()
    counts = Dict{String,Int}()
    root = ""
    for row in split("""INSTANCE_DATA""", '\n')
        id, parent, field, key, kind, payload = String.(split(row))
        @assert !haskey(tokens, id)
        tokens[id] = String(base64decode(payload))
        children[id] = String[]
        labels[id] = key == "-" ? "" : String(base64decode(key))
        if parent == "-"
            @assert isempty(root)
            root = id
        else
            push!(children[parent], id)
        end
        if field != "-"
            counts[field] = get(counts, field, 0) + 1
        end
        if kind == "object" || kind == "array"
            @assert tokens[id] == (kind == "object" ? "{" : "[")
        end
    end
    @assert sum(values(counts); init=0) == BOUND_TOTAL
    for row in split("""SCHEMA_COUNTS""", '\n')
        id, expected = split(row)
        @assert pop!(counts, id, 0) == parse(Int, expected)
    end
    @assert isempty(counts)
    io = IOBuffer()
    function emit(id)
        token = tokens[id]
        print(io, labels[id], token)
        if token == "{" || token == "["
            for (index, child) in enumerate(children[id])
                index > 1 && print(io, ',')
                emit(child)
            end
            print(io, token == "{" ? "}" : "]")
        else
            @assert isempty(children[id])
        end
    end
    emit(root)
    result = take!(io)
    @assert bytes2hex(sha256(result)) == "RECORD_DIGEST"
    write(stdout, result)
end

reconstruct()
