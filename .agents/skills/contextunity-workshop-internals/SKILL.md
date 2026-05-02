---
name: contextunity-workshop-internals
description: "Architectural rules and constraints for ContextWorkshop (IDE, Visual Builder, and Pulumi Automation)."
---

# ContextWorkshop Rules (The IDE)

## Role
ContextWorkshop is the visual development environment, control plane, and real-time debugger for the ContextUnity ecosystem.

## Core Responsibilities
- **Visual Builder**: Design and edit agent graphs using React Flow.
- **Infrastructure Orchestration**: Deploy and manage service infrastructure using the **Pulumi Automation API**.
- **Real-time Debugger**: Live tailing of logs and tracing of `ContextUnit` flows across services.
- **Evaluation**: Integrate with evaluation frameworks (Ragas, DeepEval) to test RAG quality.

## Technical Standards
- **FrontendStack**: React + React Flow.
- **BackendStack**: Python + Pulumi.
- **Aesthetic**: Premium, responsive interface following "clean design" principles.
- **Connectivity**: Uses ContextRouter as the communication gateway for agent management.

## Constraints
- **Separation of Logic**: The workshop manages the lifecycle and visualization but does not contain the business logic of the agents themselves.
- **Security**: Requires high-privilege credentials for Pulumi deployments, which must be handled with extreme care.
