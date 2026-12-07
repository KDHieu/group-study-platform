# Group Study Platform

A social learning platform for collaborative study,
real-time communication, and knowledge sharing.

## 1. Overview

Group Study Platform is a web application designed to
support online collaborative learning through study
groups and social networking features.

The project is developed for the Software Architecture
course.

### Main features

- User registration and authentication using JWT.
- User profile and avatar management.
- User search and friend management.
- Public and private study groups.
- Private group membership approval.
- Real-time group text messaging.
- Voice messages.
- Study Room workspace.
- Multiple video and audio call rooms.
- Direct messaging between accepted friends.
- Daily learning challenges.
- Challenge history and streak tracking.

## 2. System Architecture

The Phase 1 system uses a layered monolithic business
backend combined with an API Gateway.

Business domains are organized into dedicated services
within a single Spring Boot backend application.

The backend is not yet decomposed into independently
deployed business microservices.

### Architecture overview

```text
React + TypeScript Frontend
          |
          | REST / WebSocket
          v
Spring Cloud API Gateway
          |
          v
Spring Boot Backend
          |
          +-------------------+
          |                   |
     Controllers         Spring Security
          |
       Services
          |
     Repositories
          |
     JPA / Hibernate
          |
      PostgreSQL

Additional infrastructure:

Backend --> MinIO (media storage)
Backend --> LiveKit (call management)
Frontend <--> LiveKit (WebRTC media)
```

### Architecture components

| Component | Responsibility |
|---|---|
| Frontend | User interface and client-side state |
| API Gateway | HTTP routing, WebSocket routing and CORS |
| Controller | Request handling and API responses |
| Service | Business logic and transaction management |
| Repository | Data access and persistence queries |
| PostgreSQL | Persistent relational data storage |
| MinIO | Avatar and voice message storage |
| LiveKit | Real-time audio and video communication |

### Backend layers

```text
controller/
service/
repository/
entity/
dto/
security/
config/
exception/
```

The main business services include:

- AuthService
- UserService
- FriendService
- StudyGroupService
- StudyRoomService
- DirectMessageService
- DailyChallengeService

ObjectStorageService provides supporting object storage
operations.

See [Backend Architecture](docs/development/backend-architecture.md)
for further details.

## 3. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI | Tailwind CSS, shadcn/ui, Base UI |
| HTTP client | Axios |
| Backend | Java 17, Spring Boot 4.1.1 |
| Gateway | Spring Cloud Gateway WebFlux |
| Security | Spring Security, OAuth2 Resource Server |
| Authentication | JWT HS256 |
| ORM | Spring Data JPA, Hibernate |
| Database | PostgreSQL 16 |
| Migration | Flyway |
| Real-time messaging | WebSocket, STOMP |
| Object storage | MinIO |
| Video and audio calls | LiveKit, WebRTC |
| API documentation | SpringDoc OpenAPI |
| Deployment | Docker Compose |
| Backend testing | JUnit, Mockito, Spring Boot Test |

## 4. Project Structure

```text
group-study-platform/
├── backend/
│   ├── src/main/java/
│   ├── src/main/resources/
│   │   └── db/migration/
│   ├── src/test/
│   ├── Dockerfile
│   └── pom.xml
├── gateway/
│   ├── src/
│   ├── Dockerfile
│   └── pom.xml
├── frontend/
│   ├── src/
│   ├── Dockerfile
│   └── package.json
├── docs/
│   ├── development/
│   │   └── backend-architecture.md
│   ├── openapi.json
│   └── openapi.yaml
├── docker-compose.yml
├── .env.example
└── README.md
```

## 5. Database

PostgreSQL stores the persistent business data.
Database schema changes are managed by Flyway.

### Domain tables

| Table | Purpose |
|---|---|
| users | Accounts and user profiles |
| study_groups | Study group information |
| group_members | Study group membership |
| group_join_requests | Private group join requests |
| friend_relationships | Friend requests and friendships |
| chat_messages | Group chat messages |
| call_rooms | Study group call rooms |
| direct_messages | Private messages |
| daily_challenges | Daily learning challenges |
| daily_challenge_attempts | User challenge attempts |

### Database migrations

| Version | Description |
|---|---|
| V1 | Create users table |
| V2 | Create study groups |
| V3 | Create group members |
| V4 | Add user profile fields |
| V5 | Create friend relationships |
| V6 | Create chat messages |
| V7 | Add audio duration |
| V8 | Add group visibility |
| V9 | Create group join requests |
| V10 | Create call rooms |
| V11 | Create direct messages |
| V12 | Create daily challenges and attempts |

The migrations are executed when the backend starts.
The local Hibernate configuration validates the database
schema.

## 6. REST API

Client applications access business APIs through:

```text
http://localhost:8080/api
```

Protected endpoints require:

```http
Authorization: Bearer <access_token>
```

### Authentication

| Method | Endpoint |
|---|---|
| POST | /api/auth/register |
| POST | /api/auth/login |
| GET | /api/auth/me |

### Users

| Method | Endpoint |
|---|---|
| GET | /api/users/me/profile |
| PATCH | /api/users/me/profile |
| PATCH | /api/users/me/avatar |
| GET | /api/users/{userId}/profile |
| GET | /api/users/{userId}/avatar |
| GET | /api/users/search |

### Friends

| Method | Endpoint |
|---|---|
| GET | /api/friends |
| POST | /api/friends/requests/{userId} |
| GET | /api/friends/requests/incoming |
| GET | /api/friends/requests/outgoing |
| POST | /api/friends/requests/{requestId}/accept |
| POST | /api/friends/requests/{requestId}/reject |
| DELETE | /api/friends/requests/{requestId} |
| DELETE | /api/friends/{friendUserId} |

### Study groups

| Method | Endpoint |
|---|---|
| POST | /api/groups |
| GET | /api/groups |
| GET | /api/groups/mine |
| GET | /api/groups/{groupId} |
| DELETE | /api/groups/{groupId} |
| POST | /api/groups/{groupId}/join |
| GET | /api/groups/{groupId}/join-request/me |
| GET | /api/groups/{groupId}/join-requests |
| POST | /api/groups/{groupId}/join-requests/{requestId}/approve |
| POST | /api/groups/{groupId}/join-requests/{requestId}/reject |
| DELETE | /api/groups/{groupId}/members/me |
| GET | /api/groups/{groupId}/members |

### Study Room

| Method | Endpoint |
|---|---|
| GET | /api/groups/{groupId}/messages |
| POST | /api/groups/{groupId}/messages/audio |
| GET | /api/groups/{groupId}/messages/{messageId}/audio |
| GET | /api/groups/{groupId}/call-rooms |
| POST | /api/groups/{groupId}/call-rooms |
| POST | /api/groups/{groupId}/call-rooms/{callRoomId}/token |

### Direct messages

| Method | Endpoint |
|---|---|
| GET | /api/messages/conversations |
| GET | /api/messages/{userId} |
| POST | /api/messages/{userId} |

### Daily challenges

| Method | Endpoint |
|---|---|
| GET | /api/challenges/today |
| POST | /api/challenges/today/submit |
| GET | /api/challenges/history |
| GET | /api/challenges/streak |

The Phase 1 daily challenge catalog contains predefined
questions selected deterministically by date.
A daily challenge is persisted in the database when
required.

### OpenAPI documentation

The running backend provides:

- Swagger UI:
  http://localhost:8081/swagger-ui.html
- OpenAPI JSON:
  http://localhost:8081/v3/api-docs
- OpenAPI YAML:
  http://localhost:8081/v3/api-docs.yaml

Exported specifications:

- [OpenAPI JSON](docs/openapi.json)
- [OpenAPI YAML](docs/openapi.yaml)

## 7. Real-time Communication

The frontend connects to the backend through the
Gateway WebSocket endpoint:

```text
ws://localhost:8080/ws
```

STOMP is used as the messaging protocol.

### STOMP destinations

| Destination | Operation |
|---|---|
| /app/groups/{groupId}/messages | Send group text message |
| /app/groups/{groupId}/typing | Send typing event |
| /topic/groups/{groupId}/messages | Subscribe to group messages |
| /topic/groups/{groupId}/typing | Subscribe to typing events |
| /user/queue/messages | Subscribe to direct messages |

Group messages are persisted before being broadcast.

Direct messages are submitted through REST and delivered
to connected users through WebSocket notifications.

Voice messages are uploaded through REST, stored in
MinIO and announced through the group message topic.

LiveKit handles WebRTC audio and video communication.
The backend manages call rooms and issues LiveKit
access tokens.

## 8. Security

The system uses stateless authentication based on
Spring Security and JSON Web Tokens.

- Passwords are hashed using BCrypt.
- JWT tokens are signed using HS256.
- HS256 requires a symmetric secret of at least 32 bytes.
- Access token lifetime is configurable.
- The default access token lifetime is 3600 seconds.
- Protected APIs validate JWT authentication.
- Business services enforce resource-level permissions.
- WebSocket connections authenticate STOMP CONNECT
  requests using JWT.
- Group topic subscriptions require group membership.
- Direct messaging is restricted to accepted friends.

Default development credentials must not be used in
production environments.

## 9. Getting Started

### Prerequisites

For Docker deployment:

- Git
- Docker
- Docker Compose v2

For local development:

- Java 17
- Maven or Maven Wrapper
- Node.js 22
- npm
- PostgreSQL 16
- MinIO
- LiveKit

### Clone the repository

```bash
git clone https://github.com/KDHieu/group-study-platform.git
cd group-study-platform
```

During Phase 1 development, use the develop branch:

```bash
git switch develop
```

### Docker deployment

Windows PowerShell:

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps
```

Linux or macOS:

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps
```

If an existing `.env` file contains your local
configuration, keep it instead of overwriting it.

### Application endpoints

| Component | Address |
|---|---|
| Frontend | http://localhost:5173 |
| API Gateway | http://localhost:8080 |
| Backend | http://localhost:8081 |
| Swagger UI | http://localhost:8081/swagger-ui.html |
| PostgreSQL | localhost:5432 |
| MinIO API | http://localhost:9000 |
| MinIO Console | http://localhost:9001 |
| LiveKit | ws://localhost:7880 |

### View logs

```bash
docker compose logs -f backend gateway
```

### Stop the application

```bash
docker compose down
```

Database and media volumes are retained by default.

## 10. Local Development

Start infrastructure:

```bash
docker compose up -d postgres minio livekit
```

Start the backend in a separate terminal.

Windows:

```powershell
cd backend
.\mvnw.cmd spring-boot:run
```

Linux or macOS:

```bash
cd backend
./mvnw spring-boot:run
```

Start the gateway in another terminal.

Windows:

```powershell
cd gateway
.\mvnw.cmd spring-boot:run
```

Linux or macOS:

```bash
cd gateway
./mvnw spring-boot:run
```

Start the frontend in another terminal:

```bash
cd frontend
npm ci
npm run dev
```

## 11. Environment Configuration

| Variable | Default |
|---|---|
| POSTGRES_DB | group_learning |
| POSTGRES_USER | postgres |
| POSTGRES_PASSWORD | postgres |
| POSTGRES_PORT | 5432 |
| BACKEND_PORT | 8081 |
| GATEWAY_PORT | 8080 |
| FRONTEND_PORT | 5173 |
| JWT_SECRET | Development secret |
| JWT_ACCESS_TOKEN_EXPIRATION_SECONDS | 3600 |
| MINIO_ROOT_USER | minioadmin |
| MINIO_ROOT_PASSWORD | minioadmin |

The backend also supports application-level variables:

- DB_URL
- DB_USERNAME
- DB_PASSWORD
- SERVER_PORT
- MINIO_ENDPOINT
- MINIO_ACCESS_KEY
- MINIO_SECRET_KEY
- MINIO_BUCKET
- LIVEKIT_INTERNAL_URL
- LIVEKIT_PUBLIC_URL
- LIVEKIT_API_KEY
- LIVEKIT_API_SECRET

The gateway supports:

- BACKEND_URL
- BACKEND_WS_URL
- SERVER_PORT

The frontend supports:

- VITE_API_BASE_URL

The Docker Compose configuration uses development
credentials and a development-mode LiveKit server.

## 12. Testing

Run backend tests on Windows:

```powershell
cd backend
.\mvnw.cmd test
```

Run gateway tests:

```powershell
cd gateway
.\mvnw.cmd test
```

Run frontend static checks:

```bash
cd frontend
npm ci
npm run lint
npm run build
```

Tests that load the Spring application context may
require configured infrastructure.

## 13. Development Workflow

Development tasks are tracked using Jira.

```text
Jira Task
    -> Feature Branch
    -> Implementation
    -> Testing
    -> Commit
    -> Pull Request
    -> Review
    -> Merge into develop
    -> Jira Done
```

Branch naming examples:

```text
feat/GSS-21-daily-challenge
docs/GSS-22-readme
```

## 14. Project Phases

### Phase 1 - Baseline

- Implement core business functionality.
- Establish the layered backend architecture.
- Provide API documentation.
- Provide reproducible deployment.
- Verify system functionality.
- Establish baseline performance measurements.

### Phase 2 - Architecture Optimization

- Analyze baseline performance and bottlenecks.
- Select appropriate architecture and design patterns.
- Improve relevant software quality attributes.
- Compare the optimized system against the baseline.

Performance experiments will use Kaggle CPU with
controlled workloads and environment settings.

## 15. License

This project is developed for educational purposes
as part of the Software Architecture course.