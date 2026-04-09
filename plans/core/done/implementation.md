# ContextCore: Shared Infrastructure & Contracts

## Overview

ContextCore is the foundational library used by all services (Brain, Router, Worker, Commerce). It enforces consistency in configuration, security, and communication.

## 1. Proto Contracts (`protos/`)
*   **`brain.proto`**: Defines Knowledge Store API (Search, Graph, Ingest).
*   **`commerce.proto`**: Defines PIM API (Products, Orders, Stock).
*   **`router.proto`**: Defines Agent/Chat API.

## 2. Security (`security/`)
*   **`ContextToken`**: Universal JWT-based identity token.
*   **`TokenBuilder`**: Helper to mint service tokens.
*   **`Permission`**: Standardized permission strings (e.g., `read:products`).

## 3. Configuration (`config/`)
*   **`BaseConfig`**: Pydantic base class for all service configs.
*   **`SharedConfig`**: Configs common to all (LOG_LEVEL, ENV, etc.).

## 4. Implementation Status
*   [x] **ContextToken**: Implemented and used in Worker/Gardener.
*   [x] **Protos**: Basic definitions exist.
*   [x] **gRPC Stubs**: Python stubs generation needs automation/CI. (Moved to `infra` plans)
