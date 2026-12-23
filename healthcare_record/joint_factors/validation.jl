using SHA, JSON
# Offline, deterministic admission to qualified inference. The pinned HL7
# engine performs conformance. This graph verifies the binding of its outcome.
function run_validation(spec)
    bytes=read(only(ARGS))
    cases=JSON.parse(String(copy(bytes)))
    length(cases)==length(spec.checks) || error("Receipt count mismatch")
    result=[]
    for (r,ref) in zip(cases,spec.checks)
        ref.id==r.id || error("Unexpected evidence ordering")
        if ref.redacted
            push!(result,(;id=r.id,verified=false,admit=false,status="redacted"))
            continue
        end
        ok=bytes2hex(sha256(r.source))==ref.source_sha256 &&
           bytes2hex(sha256(r.body))==ref.receipt_sha256
        v=JSON.parse(r.body)
        ok=ok && v.source_sha256==ref.source_sha256 && v.status==ref.status &&
            v.suite==spec.suite && v.validator_sha256==spec.provenance.validator_sha256
        admit=ok && v.status=="conformant" &&
              all(i->!(i.severity in ("error","fatal")),get(v.outcome,:issue,[]))
        push!(result,(;id=r.id,verified=ok,admit,status=ok ? v.status : "mismatch"))
    end
    return (;inputs_sha256=bytes2hex(sha256(bytes)),outputs=result)
end
