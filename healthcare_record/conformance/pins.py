"""Pinned release artifacts. Refresh only with the entire qualification suite."""

VALIDATOR = "ffbde7e60e6a949a0bc6f73461732f06f47fad96e2df13bd95094c83e5143e37"
MIMIC_FSH = "f71de95f2e5393c5f6bf65b14857e7e876af384c45c52eccf126016042acd66e"
MIMIC_IG = "40e4021d04d9572bf5166722850613014fbb9833c8540e335bab0da0caa04bef"
PACKAGES = {
    "hl7.fhir.r4.core#4.0.1": {
        "sha256": "b090bf929e1f665cf2c91583720849695bc38d2892a7c5037c56cb00817fb091",
        "dependencies": [],
        "tree": "aa394da25f59ab0f1481253887423314e61742a5e61b86e1ecdae0732e313331",
    },
    "hl7.fhir.r4.examples#4.0.1": {
        "sha256": "02aa10ea545301b1e14277123dd43a2a3a9297e6345de677801866df8afe7270",
        "dependencies": [],
        "tree": "275fdc0e466dad70e73c2547fda50dadc681ca8494e03a43fe8622d33cd931f7",
    },
    "hl7.fhir.r5.core#5.0.0": {
        "sha256": "74b27cd1bfce9e80eaceac431edf230b0945a443564fbf5512f82e5fa50a80d4",
        "dependencies": [],
        "tree": "a246531e21519103a1e19e918c98677ef0e613dc82bf17551051a1944c890290",
    },
    "hl7.fhir.r5.examples#5.0.0": {
        "sha256": "129eb96eaeab3b14b4c3a89a2e3593a0a79ebddb56ef46e15fac6928a0a5976e",
        "dependencies": [],
        "tree": "f2c3dde33eb214b62583d75c49cd26834e690575a3d90f392b139673b2db3eaa",
    },
    "hl7.fhir.us.core#4.0.0": {
        "sha256": "a3f23ddc2f4d0dd980cec7856f3b6659130d506350662b88af86a1f972cc52e2",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.bulkdata#1.0.1",
            "us.nlm.vsac#0.3.0",
        ],
        "tree": "6fef0745c7490646391dfd4a4d7e5f227120bd04d9b8934cb389ab7138db9265",
    },
    "hl7.fhir.us.core#9.0.0": {
        "sha256": "d7b54d2ec2a48cea94ffea5d939ad67a681f80b94d69594a08cebac36da9e059",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.3.0",
            "hl7.fhir.uv.sdc#4.0.0",
            "hl7.fhir.uv.smart-app-launch#2.2.0",
            "hl7.fhir.uv.xver-r5.r4#0.1.0",
            "hl7.terminology.r4#7.1.0",
            "us.cdc.phinvads#0.12.0",
        ],
        "tree": "9d9fdad011afd25117080efecbfa9eedc81c335808d65175fb262bc36ffd84a3",
    },
    "hl7.fhir.uv.bulkdata#1.0.1": {
        "sha256": "12e5fca421854a3ca686894036f722489107474c571d14eced07349451e5b43f",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "b09e45cf096f28cc5a5cfb7fbeb2860e9a1c197ce380ac68eec8697dfbc84a4b",
    },
    "hl7.fhir.uv.extensions#5.1.0-snapshot1": {
        "sha256": "8a1f92c1e77535cb2ae21b69028de81a21ea27bd24d0a76c43c7224b8f46b35c",
        "dependencies": ["hl7.terminology.r5#5.3.0"],
        "tree": "8b626d8b989f85218351fe7c6224be013912f4e609e8718e05fa24fee1893f7b",
    },
    "hl7.fhir.uv.extensions.r4#1.0.0": {
        "sha256": "b270eb5b0ea3d015398a5af6c86cab2718070cbb850e366ef050ce6d6eb4a9d3",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "72b9ec19e66c8741605362a0040345f5a93086a27b22e30521bb4a18ce7636ea",
    },
    "hl7.fhir.uv.extensions.r4#5.2.0": {
        "sha256": "b406e75575f05676559d0759770c5939d023ee72fb2ef38e0b3259328487720a",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "6a2bb11eeba9bce9c1225d6058817d602351e67100d4cec7926c928745d4604c",
    },
    "hl7.fhir.uv.extensions.r4#5.3.0-ballot-tc1": {
        "sha256": "5f5d1e88052d615453e6b7a1eb4f885df36590f14b52974e5860485d16819bd9",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.terminology.r4#6.5.0"],
        "tree": "5349e6ceb99a069aedf177765a24bfddc59bb63df9f5911691c575459223f475",
    },
    "hl7.fhir.uv.extensions.r4#5.3.0": {
        "sha256": "dfbc3ac95df91ed845cc6b60920d2875f679361fa0e16f227cee93c4a9ab2104",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.terminology.r4#7.1.0"],
        "tree": "f04059db4a63ebac3b01eb8d5c7d5dad75d1904fe8e16d660ed3550dfd57fe6f",
    },
    "hl7.fhir.uv.extensions.r4#5.4.1": {
        "sha256": "6f8d9d176d3d84c7579892e3100fef8b51345e0f501bd6a85335a49ae4c761ac",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.terminology.r4#7.5.0"],
        "tree": "71e681cc6d1c4dced13840be717789570ce41b2bda10a350362ac489ca1143d1",
    },
    "hl7.fhir.uv.extensions.r5#5.2.0": {
        "sha256": "e02fc6eff0f37c1611a35aa93ef9aaa3b55ab7371a5c96f4d2a5834106a13170",
        "dependencies": ["hl7.fhir.r5.core#5.0.0"],
        "tree": "7f4c8b17999cc5d5814cf1352c332b9c3900b8fa17818f1771028837da79bcba",
    },
    "hl7.fhir.uv.extensions.r5#5.3.0": {
        "sha256": "f1039cac888d79ebd29878d7debe5e647ffe7ed962a9033da095258a03a06105",
        "dependencies": ["hl7.terminology.r5#7.1.0"],
        "tree": "114bf84c070c53b1edeb6db23a57f33cf474d08f4f0dc749dd0f4cd74d39647d",
    },
    "hl7.fhir.uv.ipa#1.1.0": {
        "sha256": "013b9f91683c496fc09eed93a8798b47dcbfb775587890fa3e11253a2409feef",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.2.0",
            "hl7.fhir.uv.smart-app-launch#2.0.0",
            "hl7.terminology.r4#6.2.0",
        ],
        "tree": "44387589c41576f28c7f7fdbf8e453287f0ce1b14f7c638c422e4feeb6789649",
    },
    "hl7.fhir.uv.ips#2.0.1": {
        "sha256": "5ebcb6d4bfbb32cd0b36b7d2165cb43c1aafc34e2849db3e37ecee07e7d781d2",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.3.0",
            "hl7.fhir.uv.ipa#1.1.0",
            "hl7.terminology.r4#7.2.0",
        ],
        "tree": "ea9be81299a817bb83bd46222b87551f4f9399f01a15f2793101a4e2a3239f4b",
    },
    "hl7.fhir.uv.sdc#4.0.0": {
        "sha256": "d785be8474c7ec7988e32e326430d9ca4aeb2cac4a1f195022e4d6f7dc5c5291",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.r4.examples#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.3.0-ballot-tc1",
            "hl7.fhir.uv.tools.r4#1.1.2",
            "hl7.fhir.uv.xver-r5.r4#0.1.0",
            "hl7.terminology.r4#7.1.0",
        ],
        "tree": "766ea6060437a5fa731872f3db909a3d679b358ba96189fdd50fb12b34606a17",
    },
    "hl7.fhir.uv.smart-app-launch#2.0.0": {
        "sha256": "627e7a64e7abe130201fbae2ee7d2cb85d7d94972458d302c4d06d59e2c7d084",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "263501c439ff3f7bfd45ff2bc0ee7c7175dac710b56bf945adfbee5f2ef554a1",
    },
    "hl7.fhir.uv.smart-app-launch#2.2.0": {
        "sha256": "0bb498dd09677684239f24d279b6da711cd814449f2f473c2970fbe881ec9c70",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions#5.1.0-snapshot1",
            "hl7.terminology#5.5.0",
        ],
        "tree": "d5f1e81b8ee683e5e89b90cdd1167d04873811a3b30591aa6ca1c918f6378de7",
    },
    "hl7.fhir.uv.tools.r4#1.1.2": {
        "sha256": "a1f166f8808629a40c4acabc16a4fbfd164d9f38f9db95b6f4b38bb69155dfe4",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.2.0",
            "hl7.terminology.r4#7.1.0",
        ],
        "tree": "6fd9d117be5e325041eba485cf22b7c8105b9c3f8cc333c53057b5ff8b724197",
    },
    "hl7.fhir.uv.tools.r4#1.3.1": {
        "sha256": "0cd448f8460b5589a1cb0c328989a465e3f6f2315f6a7d54374449ffd9f04364",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.4.1",
            "hl7.terminology.r4#7.5.0",
        ],
        "tree": "9fca8b7c03ec10877846f44f71a8659ed729622730cb8bfda65d3fa15128ff3d",
    },
    "hl7.fhir.uv.xver-r5.r4#0.1.0": {
        "sha256": "7ee6f04d78ced803dd567559a0d178bafbd2d3b71db61bbbf6b15c796a1a664d",
        "dependencies": [
            "hl7.fhir.r4.core#4.0.1",
            "hl7.fhir.uv.extensions.r4#5.2.0",
            "hl7.terminology.r4#7.1.0",
        ],
        "tree": "486a35d9a1455e28f4e17f86350e875ab247fa8a150b71ff79d822e73ccf3f97",
    },
    "hl7.fhir.xver-extensions#0.1.0": {
        "sha256": "f3bb9fa2083402e88a02b41f433655274e8a1cca563211c8f7ba6fd0badf537a",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "50e8761bffa72292322bf5ac27689226df5d89a1483060b02387fd9d82d1f802",
    },
    "hl7.terminology#5.5.0": {
        "sha256": "6d0947f9be882c06c29c693b784b751e8bd8700acdc0cf042bf4ce48d6b16698",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.fhir.uv.extensions.r4#1.0.0"],
        "tree": "7d30ff2e68a0a091ef4c552aca5a2c1bd82cc1975bbdfe11d64798b41e094af3",
    },
    "hl7.terminology.r4#6.2.0": {
        "sha256": "79404c9cc95491fc0155627cd039c401a6eb4748175328131e91b709a41300e2",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "bcac689462fc729cebecd33f73f29b1c96989e992bdc1934e5606cc217c6a857",
    },
    "hl7.terminology.r4#6.5.0": {
        "sha256": "a28b638483a11df696ed92198276236d759e41c7a3a8960c9e7e7d0a1185bd06",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.fhir.uv.extensions.r4#5.2.0"],
        "tree": "723015ea58dce2e2864600252201b563ec47f66ba24a4bfe3b25a08e079775f5",
    },
    "hl7.terminology.r4#7.1.0": {
        "sha256": "1cb0cd5601972925fcd04f2c175d9cc63a9ecd9346a91a6e735f1a865dc5fba1",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.fhir.uv.extensions.r4#5.2.0"],
        "tree": "8dd58afb1d939a2d6a397503d5221c4449c60c7e2317ce6e600221459b1d03bb",
    },
    "hl7.terminology.r4#7.2.0": {
        "sha256": "f8c33fd30f8daf78f7496540a841e3fd20585279c0e785fb97394e44d6f24fee",
        "dependencies": ["hl7.fhir.r4.core#4.0.1", "hl7.fhir.uv.extensions.r4#5.3.0"],
        "tree": "c0e7419bdcb61c0be601d61d7a108bf654a67f20477d05718817ec75c5ea2ca6",
    },
    "hl7.terminology.r4#7.5.0": {
        "sha256": "1da3004587602c3f5120061abc2309fef1f96668a477a9964354fa9af6fa6e60",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "d694403ae1f7880bdb4b1f219a91fa6869115565da67fd0e2775fa0c94b04d12",
    },
    "hl7.terminology.r5#5.3.0": {
        "sha256": "5366fbaf1b8a3d0bb69099a659d0a01377a541df284146d71f3a7dbea889d6c3",
        "dependencies": ["hl7.fhir.r5.core#5.0.0"],
        "tree": "8c9c1c5d7131d5875ab100c9b1e4543cb7e5e9dd58d0cf34066e57ff415ada18",
    },
    "hl7.terminology.r5#7.1.0": {
        "sha256": "473303108b5607aad7b910581739e8bbf3e61a625ed9e739c66e0ca597d4aefe",
        "dependencies": ["hl7.fhir.uv.extensions.r5#5.2.0"],
        "tree": "3fab971000bf53f859989d8d50350b0ac0efd8feff36b7ad13762e52ddcf8597",
    },
    "hl7.terminology.r5#7.2.0": {
        "sha256": "c4140555dc9a7093adb686d56c4a8e58fc6e7b40a96f8345afa0c209674fe536",
        "dependencies": ["hl7.fhir.uv.extensions.r5#5.3.0"],
        "tree": "72ee1298bbd789e12e5d19bec529a9ba949d1097bb3bd218cc169b7c70fe7cef",
    },
    "us.cdc.phinvads#0.12.0": {
        "sha256": "cf565971a6bcca3193de4d7ff71f5c443fc4e00adaeef8c88416d21c778e3a3f",
        "dependencies": ["hl7.fhir.r4.core#4.0.1"],
        "tree": "b01300f5ffad1f9766039c943c323b3a397dbe1d4d0d1bb87acfbe99f90075c8",
    },
    "us.nlm.vsac#0.3.0": {
        "sha256": "34bf5928954036b8eb0a4c67f6d50d140f5b9b726c25479e19ef6e7287af4156",
        "dependencies": [],
        "tree": "852b369b37642ecdae85057bdd04197764fbf49d15e11cd90c3b35bd87a0d2cd",
    },
}

# Positive witnesses for explicitly included concepts only. No exclusions.
CONCEPTS = {
    "http://hl7.org/fhir/ValueSet/observation-vitalsignresult|4.0.1": {
        "source_sha256": "204439ae320b0f239b305bde39f4ed8a13521a9d939436792dd850cc58c9771f",
        "explicit": [
            ["http://loinc.org", "85353-1"],
            ["http://loinc.org", "9279-1"],
            ["http://loinc.org", "8867-4"],
            ["http://loinc.org", "2708-6"],
            ["http://loinc.org", "8310-5"],
            ["http://loinc.org", "8302-2"],
            ["http://loinc.org", "9843-4"],
            ["http://loinc.org", "29463-7"],
            ["http://loinc.org", "39156-5"],
            ["http://loinc.org", "85354-9"],
            ["http://loinc.org", "8480-6"],
            ["http://loinc.org", "8462-4"],
            ["http://loinc.org", "8478-0"],
        ],
    },
    "http://hl7.org/fhir/ValueSet/observation-vitalsignresult|5.0.0": {
        "source_sha256": "ba77186228c03b53902b91ce7e384cbc75aaf4fb4a87de30fa4e3285c256a230",
        "explicit": [
            ["http://loinc.org", "85353-1"],
            ["http://loinc.org", "9279-1"],
            ["http://loinc.org", "8867-4"],
            ["http://loinc.org", "2708-6"],
            ["http://loinc.org", "8310-5"],
            ["http://loinc.org", "8302-2"],
            ["http://loinc.org", "9843-4"],
            ["http://loinc.org", "29463-7"],
            ["http://loinc.org", "39156-5"],
            ["http://loinc.org", "85354-9"],
            ["http://loinc.org", "8480-6"],
            ["http://loinc.org", "8462-4"],
            ["http://loinc.org", "8478-0"],
        ],
    },
    "http://mimic.mit.edu/fhir/mimic/ValueSet/mimic-encounter-type|2.0": {
        "source_sha256": "356d1a10d1fd71e26baafe738f783f989b941ef32ccd371254a95c7257965fa0",
        "explicit": [["http://snomed.info/sct", "308335008"]],
    },
    "http://mimic.mit.edu/fhir/mimic/ValueSet/mimic-observation-type-vital": {
        "source_sha256": "e28a97f88c2b9d39de068a3bd58ca6e3925d1659f1db165c7e3a93ea6ce2198c",
        "explicit": [
            ["http://loinc.org", "8310-5"],
            ["http://loinc.org", "8867-4"],
            ["http://loinc.org", "9279-1"],
            ["http://loinc.org", "2708-6"],
            ["http://loinc.org", "85354-9"],
        ],
    },
    "http://mimic.mit.edu/fhir/mimic/ValueSet/mimic-procedure-types-ed": {
        "source_sha256": "7d2a4c5cfa21a37b8f650753b8a40cad97cbfb6af50efb1a1c166d6b937f5e0b",
        "explicit": [
            ["http://snomed.info/sct", "386478007"],
            ["http://snomed.info/sct", "410188000"],
        ],
    },
}
