# Backend Architecture

## 1. Architectural Style

The Phase 1 business backend is implemented as a
layered monolithic application.

All business domains are deployed within one
Spring Boot application and share a PostgreSQL database.

An independently deployed Spring Cloud Gateway
provides a common entry point for business APIs
and WebSocket connections.

Business services are separated by responsibility
within the backend, but they are not independently
deployed microservices.

## 2. Logical Architecture

```mermaid
flowchart TD
    Client[React Frontend]
    Gateway[Spring Cloud Gateway]
    Security[Spring Security]
    Controller[Controller Layer]
    Service[Service Layer]
    Repository[Repository Layer]
    ORM[JPA / Hibernate]
    DB[(PostgreSQL)]
    Storage[MinIO]
    Video[LiveKit]

    Client --> Gateway
    Gateway --> Security
    Security --> Controller
    Controller --> Service
    Service --> Repository
    Repository --> ORM
    ORM --> DB
    Service --> Storage
    Service --> Video
    Client <--> Video
```

## 3. Layer Responsibilities

### Controller Layer

- Receives HTTP requests.
- Validates request DTOs.
- Extracts authenticated user information.
- Delegates business operations to services.
- Returns response DTOs and HTTP status codes.

### Service Layer

- Implements business rules.
- Coordinates repository operations.
- Enforces domain-level authorization.
- Manages transaction boundaries.
- Coordinates supporting infrastructure.
- Maps domain data to response DTOs.

### Repository Layer

- Provides persistence operations.
- Defines database queries.
- Supports pagination and filtering.
- Uses Spring Data JPA.

### Persistence Layer

- Maps Java entities to relational tables.
- Uses Hibernate as the JPA implementation.
- Executes database queries against PostgreSQL.
- Supports relational integrity and transactions.

## 4. Business Domains

| Service | Responsibility |
|---|---|
| AuthService | Registration and authentication |
| UserService | Profiles, avatars and user search |
| FriendService | Friend requests and friendships |
| StudyGroupService | Groups, membership and join requests |
| StudyRoomService | Group messages and call rooms |
| DirectMessageService | Private messaging |
| DailyChallengeService | Challenges, attempts and streaks |
| ObjectStorageService | Supporting media storage operations |

## 5. Request Processing

```mermaid
sequenceDiagram
    participant C as Client
    participant G as API Gateway
    participant A as Spring Security
    participant CT as Controller
    participant S as Service
    participant R as Repository
    participant D as PostgreSQL

    C->>G: HTTP request with JWT
    G->>A: Forward request
    A->>A: Validate token
    A->>CT: Authenticated request
    CT->>S: Business operation
    S->>R: Persistence operation
    R->>D: SQL through Hibernate
    D-->>R: Database result
    R-->>S: Entity or projection
    S-->>CT: Response DTO
    CT-->>G: HTTP response
    G-->>C: JSON response
```

## 6. API Gateway

The gateway is responsible for:

- Routing authentication requests.
- Routing user and friend requests.
- Routing study group requests.
- Routing direct messaging requests.
- Routing daily challenge requests.
- Routing WebSocket connections.
- Applying CORS configuration.

Configured route groups:

```text
/api/auth/**
/api/users/**
/api/friends/**
/api/groups/**
/api/messages/**
/api/challenges/**
/ws
/ws/**
```

All business routes currently target the same backend.

## 7. Authentication and Authorization

Spring Security uses stateless JWT authentication.

The JWT configuration uses HS256 with a symmetric
signing secret.

The security filter chain authenticates protected HTTP
requests before they reach business controllers.

Business services perform additional authorization,
including group membership, ownership and friendship
checks where required.

WebSocket authentication and subscription authorization
are handled separately through STOMP interception.

## 8. Real-time Messaging

The system uses Spring WebSocket with STOMP
and an in-process simple message broker.

Group text messaging flow:

```text
Client SEND
    -> Gateway WebSocket route
    -> StudyRoomWebSocketController
    -> StudyRoomService
    -> Repository
    -> PostgreSQL
    -> Group topic broadcast
    -> Subscribed clients
```

Private messages are submitted through REST and
published to user-specific WebSocket destinations.

The simple broker is local to the backend process.
Cross-instance message distribution is not part of
the Phase 1 architecture.

## 9. Media Storage

MinIO stores supported binary media objects.

The backend handles file validation, upload,
retrieval and access control where applicable.

PostgreSQL stores business records and references
associated with stored media.

## 10. Video and Audio Calls

LiveKit provides WebRTC communication.

The backend manages study group call rooms and
creates access tokens for authorized participants.

Media communication is handled by LiveKit rather
than being streamed through Spring MVC controllers.

## 11. Data Management

PostgreSQL is the relational source of truth for
business data.

Flyway manages incremental schema migrations.

The backend uses JPA entities and repositories for
data persistence.

Transactional business operations use Spring
transaction management.

Request and response DTOs separate the external
API representation from persistence entities.

## 12. Architecture Trade-offs

### Advantages

- Simple deployment of business functionality.
- Clear separation of layer responsibilities.
- Straightforward transaction management.
- Lower operational complexity.
- Suitable for establishing a performance baseline.

### Limitations

- Business services share one deployment unit.
- Independent scaling of business domains is limited.
- Database contention may affect multiple features.
- The in-process WebSocket broker is instance-local.

## 13. Baseline Evaluation

Phase 1 establishes the reference implementation
for future architecture improvements.

The initial REST benchmark targets:

```text
Load Generator
    -> API Gateway
    -> Spring Boot Backend
    -> PostgreSQL
```

Measurements should include:

- Request throughput.
- Average response time.
- P95 and P99 response time.
- Request error rate.
- CPU utilization.
- Memory utilization.

The baseline and optimized versions must be evaluated
using equivalent datasets, workloads and resource
configurations.

Architecture optimizations will be evaluated in
Phase 2 after baseline measurements are available.