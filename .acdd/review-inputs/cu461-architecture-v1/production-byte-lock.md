# CU-461 production-byte lock

- **Baseline commit:** `f482393601be5462a16fc8711ee5b71c03b47f25`
- **Purpose:** Bind the pre-existing dirty implementation bytes reviewed by the remediated `architecture/v1`; this does not claim equality with the baseline commit.
- **Generated UTC:** `2026-07-23T16:25:00Z`
- **Format:** repository-relative path, porcelain status against current worktree/baseline, SHA-256 of current bytes.

| Path | Status | SHA-256 |
|---|---:|---|
| `packages/core/protos/brain.proto` | `--` | `sha256:40945d1fa8e94217035d221afad6ab55ac0452ac84a81d21d75db28ec1a85ac0` |
| `packages/core/src/contextunity/core/search_cells.py` | `??` | `sha256:11cbaa870e6973281f067ed1cac83dde52b5581d137ae1006d8354e52cef8823` |
| `packages/core/src/contextunity/core/sdk/clients/brain/search_cells.py` | `??` | `sha256:71ee9ffa4f85cee1d390a403d6df759b5a7cef3ba2e01a3b2a44e4dcb16a6bfd` |
| `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py` | ` M` | `sha256:771a08e4995aae282f719d55553171960d4643b6f3cb255029ebf13eb2d39fc6` |
| `packages/core/src/contextunity/core/__init__.py` | ` M` | `sha256:6623bd1975db5518d3269c30fbbc947cbf172c470c722b0560eb77019dc5d18a` |
| `services/brain/src/contextunity/brain/service/handlers/cell_search.py` | ` M` | `sha256:76888e0beb277a67837ec6270221fa32ad09082ede3b79d3d9d84f01d94ca592` |
| `services/brain/src/contextunity/brain/search_cells.py` | `??` | `sha256:ab218612c63e15086884b0a24f60059907d40ee320246a0783b9ff5c44975f97` |
| `services/brain/src/contextunity/brain/core/config/main.py` | ` M` | `sha256:2f586f5274a77097c50168c9ad406e3afa5db2eb3dca2da6f0c06a973adeff96` |
| `services/brain/src/contextunity/brain/storage/protocols/knowledge.py` | ` M` | `sha256:73c0ca63abef5b17af66eb30e1f6e411390ef9a04a6636a95afc8067d1dc5860` |
| `services/brain/src/contextunity/brain/storage/sqlite/search.py` | ` M` | `sha256:9e7838e0c22a8ff75283cc72bdd0139964487ac4336d0b91f28ff2ecfa47450a` |
| `services/brain/src/contextunity/brain/storage/postgres/store/search.py` | ` M` | `sha256:6c9935d5579609b5b91462bf1a40b43efb397a17e1b546a7785c771dee542f4f` |
| `services/router/src/contextunity/router/service/mixins/execution/runtime_scope.py` | `??` | `sha256:cdddd79a6a123fc312633e597f547241609d8228c6453e532c7f3c672ba612fb` |
| `services/router/src/contextunity/router/cortex/brain_reads/contracts.py` | ` M` | `sha256:5584f76b1ae8e5fd487e55f6ae1313e8d230c0721a78d4bef80c59dc2edbb04e` |
| `services/router/src/contextunity/router/cortex/brain_reads/control.py` | ` M` | `sha256:800707ff07a9004456a165ccaccc1dd0c0cd39f3034ced9917308156790b6824` |
| `services/router/src/contextunity/router/cortex/brain_reads/run_cache.py` | ` M` | `sha256:4e52795ba56be08d99884405ef88e3b6e244f2bf067e2b861331415dba0d01b8` |
| `services/router/src/contextunity/router/core/memory.py` | ` M` | `sha256:26c500554ed2a9c3ccea75023238ecde95c70f69046a16b81930ebe59808ad9f` |
| `services/router/src/contextunity/router/modules/providers/storage/brain.py` | ` M` | `sha256:46dfd9efb60264f4264c40de1e60c070ee31902ff518525c5ac73c72790b704f` |
| `services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py` | ` M` | `sha256:55e0d425608a6619a380532f920ab98323dce4b21521829eb08e9824dcd13651` |
| `services/router/src/contextunity/router/cortex/udb_reporter.py` | ` M` | `sha256:db0bcf0a8457be859c61ba094e9bacfb254f6ac5e54d04ff45778b0437e2d147` |
| `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py` | ` M` | `sha256:4a68c4ce8f9960ef076fb04d547ba6bac996c03ac87d9cebac3fc96214afd942` |
| `packages/core/tests/test_search_cells_contract.py` | `??` | `sha256:1c3070c309728c98e12e9f1f0c1685969f0e3479f6f0263d0896ede116be992a` |
| `packages/core/tests/test_search_cells_sdk.py` | `??` | `sha256:4ffd6b1fbd71597efe51bb9f7c29337230f3639fb8187537630da685426eca50` |
| `packages/core/tests/test_protobuf.py` | `--` | `sha256:18390d75ce686a7cad9dd1dc99e708138ee83810f724a8b55aa14e48910eca55` |
| `services/brain/tests/unit/test_search_cells_use_case.py` | `??` | `sha256:df59753a09e7b42a422fd206cf6e0e53a46c12d8c0c02d076cfe23c158c2b183` |
| `services/brain/tests/integration/test_scope_path_retrieval.py` | `--` | `sha256:1e6c056eb6ae05aaa440a9c73c4e3f09e7173ed6c6012ada3dc401edb4c58ada` |
| `services/router/tests/unit/test_execution_scope.py` | `??` | `sha256:4dc5df9a6f011efa248125a82de6318bf626edeb006322ce40e82cb645321f65` |
| `services/router/tests/unit/test_brain_provider.py` | ` M` | `sha256:243c764a9e8f4afac336bb48f46ba5999aac13c8824f02e38d8a5cd7182926bf` |
| `services/router/tests/unit/cortex/test_brain_executors.py` | ` M` | `sha256:92991de71842c76c7c234e468e0189f888397c2bb1fc8d3be1f4da6666b488f3` |
| `services/router/tests/unit/cortex/test_platform_tools_brain.py` | ` M` | `sha256:333438708309535a6c2c4b62661c4108681e386d0d3416243c69b6ef086290dd` |
| `services/router/tests/unit/cortex/test_udb_reporter.py` | ` M` | `sha256:a79a3497d20b76fa37e8881934a428ad94be3b17b23e8c49bcd893af611ef085` |
| `services/forge/tests/test_docs_search.py` | ` M` | `sha256:dd019a7b1b7b8c5a9d12502bb48e6173b6ff0e98ed48009c45342297f60271bf` |
| `tests/integration_inproc/test_braincell_canonical_surface_inproc.py` | ` M` | `sha256:a840f9a5ceb63f66476d6c24a94d46b62aa7937e5af6348f2f98c6b7b7a50a46` |
| `tests/integration_inproc/test_brain_read_bulkhead_inproc.py` | ` M` | `sha256:b46a43dd56bb65f110a2da22f13e2545c4df6c2c7a605157948404c54e0bc26f` |
| `services/brain/brain.yaml.example` | ` M` | `sha256:b4ec15ccef3f43f14588a7f81bf25920c414ed92db5cd945287e453596cd2832` |
| `docs/reference/api/packages-core.md` | ` M` | `sha256:3e47cf70dc2951387aac5cab78352f08b2cf95726281c7af0cb431f19a053725` |
| `docs/reference/api/services-brain.md` | ` M` | `sha256:a2b1251548ed5a64cbfc33392d9edd14828ed9202d0fa83d90d2bb124d4ab6d3` |
| `docs/reference/api/services-router.md` | ` M` | `sha256:41c0d40dfa9f69c899c05a56270c54dcb220846278af3a320f401c9aae1ed5e7` |
| `docs/architecture/brain-service.md` | ` M` | `sha256:ca1e029112a88452a2cdbf37406465fa14940859a29e96da9ba40618b86b26f1` |
| `packages/core/README.md` | ` M` | `sha256:7988dd9edc27e33c20d4f77362e4f8828216b02fd656e05fd036ba93cf5d1b02` |
| `website/src/content/docs/core/brain-client.md` | ` M` | `sha256:e3d0b6792a0eca876f91ba1bb32cc2e1238e5e0ca47af07c9d32ad005d7a2c06` |
