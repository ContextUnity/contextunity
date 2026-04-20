# On-Premise File Scanner Integration (Magika)
**Initiative**: services/shield
**Priority**: Low
**Status**: 📋 Planning

## 1. Context & Goal
Integrate Google's Magika (an AI-powered file content type detection tool) into the `shield` service to act as an on-premise file scanner. The goal is to accurately identify file content types for any file crossing the ContextUnity ecosystem, enabling robust threat detection and threat level classification without relying solely on file extensions.
**Rationale & Impact (MANDATORY)**: Accurately determining file types using AI (Magika) prevents malicious files from masquerading as safe extensions (e.g., an executable disguised as a `.txt` or `.png`). By performing this at the `shield` level (Security: AI Firewall, compliance, policy engine), we can enforce policies, route files to specialized threat scanners based on actual content, and improve the ecosystem's overall security posture.

## 2. Boundaries & Invariants
- The implementation MUST reside within `services/shield` as it acts as the ecosystem's security layer.
- Must not block synchronous operations unnecessarily; integration should be fast (Magika is ~5ms) but consider asynchronous scanning for very large payloads or batch operations if needed.
- No third-party API dependencies (Magika models run locally).
- Must adhere to the `ContextUnit` protocol and `ContextToken` permissions for accessing files and reporting threat levels.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Configure Environment & Dependency Integration**
  - Add `magika` to the `shield` service's dependencies (`pyproject.toml` or equivalent).
- [ ] **Phase 2: Core Scanner Implementation**
  - Implement a `MagikaFileScanner` inside `services/shield/src/contextunity/shield/scanners/` (or equivalent directory).
  - Define threat levels (e.g., Safe, Suspicious, Malicious) and map Magika's output (content types) against allowed/disallowed types per tenant policy.
- [ ] **Phase 3: Service Integration & Routing**
  - Hook the scanner into the file ingestion/upload pathway within the ContextUnity ecosystem, likely intercepted by `shield` via gRPC contracts.
  - Implement threat level tagging on scanned files.
- [ ] **Phase 4: Documentation (Documentation Standard)**
  - Update `services/shield/README.md` to mention the Magika-powered on-premise file scanning.
  - Update `services/shield/AGENTS.md` with rules for extending or modifying the scanner.
  - Document the feature in the Astro site (`docs/website/src/content/docs/shield/`).
  - Update roadmap in `docs/website/src/content/docs/core/roadmap.md`.

## 4. User Review Required
> [!IMPORTANT]
> This plan introduces a new dependency (`magika`) and intercepts file payloads crossing the system. Please confirm if the `shield` service should block immediately upon detection of a threat or tag the file for asynchronous review. Approve this plan to proceed with the implementation.
