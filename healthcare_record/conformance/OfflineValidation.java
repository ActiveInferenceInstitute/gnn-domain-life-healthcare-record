// Batch adapter to the HL7 engine distributed in the pinned validator_cli.jar.
// A process owns one release and one guide, with all web access disabled.
import java.io.*;
import java.util.*;
import java.nio.charset.StandardCharsets;
import com.google.gson.Gson;
import org.hl7.fhir.model.utilities.formats.FhirFormat;
import org.hl7.fhir.validation.ValidationEngine;
import org.hl7.fhir.model.core.formats.JsonParser;
import org.hl7.fhir.model.core.StructureDefinition;
import org.hl7.fhir.utilities.ByteProvider;
import org.hl7.fhir.utilities.http.ManagedWebAccess;
import org.hl7.fhir.validation.service.model.InstanceValidatorParameters;

public final class OfflineValidation {
    record Request(String data, List<String> profiles, boolean snapshot) {}
    @SuppressWarnings({"deprecation", "removal"})
    public static void main(String[] args) throws Exception {
        ManagedWebAccess.setAccessPolicy(ManagedWebAccess.WebAccessPolicy.PROHIBITED);
        var output = System.out;
        System.setOut(System.err);
        var engine = new ValidationEngine.ValidationEngineBuilder()
            .withNoTerminologyServer().withVersion(args[0]).fromSource(args[1]);
        engine.getContext().setNoTerminologyServer(true);
        for(int i = 2; i < args.length; i++) {
            engine.getIgLoader().loadIg(engine.getIgs(), engine.getBinaries(), args[i], false);
        }
        var gson = new Gson();
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        while ((line = input.readLine()) != null) {
            var request = gson.fromJson(line, Request.class);
            byte[] raw = Base64.getDecoder().decode(request.data());
            try {
                byte[] result;
                if (request.snapshot()) {
                    result = engine.generateSnapshot(raw, FhirFormat.JSON);
                } else {
                    for (var canonical : request.profiles()) {
                        var profile = engine.getContext().fetchResource(StructureDefinition.class, canonical);
                        if (profile == null || (canonical.contains("|") &&
                            !canonical.substring(canonical.indexOf('|')+1).equals(profile.getVersion()))) {
                            throw new IllegalArgumentException("Missing or mismatched profile " + canonical);
                        }
                    }
                    var params = new InstanceValidatorParameters()
                        .setShowMessageIds(true).setNoInvariants(false).setWantInvariantsInMessages(true)
                        .setCodeSystemValidationSizeLimit(Integer.MAX_VALUE).setProfiles(request.profiles());
                    var outcome = engine.validate("input.json", ByteProvider.forBytes(raw),
                        FhirFormat.JSON, params, new ArrayList<>());
                    var buffer = new ByteArrayOutputStream();
                    new JsonParser(engine.getContext().getModelContext()).compose(buffer, outcome);
                    result = buffer.toByteArray();
                }
                output.println("FHIR-RESULT:" + Base64.getEncoder().encodeToString(result));
            } catch (Exception | Error e) {
                // HL7 throws plain Error for unsupported input, e.g. an unknown profile.
                if (e instanceof VirtualMachineError vm) throw vm;
                if (e instanceof LinkageError link) throw link;
                if (e instanceof ThreadDeath stop) throw stop;
                var error = gson.toJson(Map.of("validator_failure", e.toString()));
                output.println("FHIR-RESULT:" + Base64.getEncoder().encodeToString(error.getBytes(StandardCharsets.UTF_8)));
            }
        }
    }
}
