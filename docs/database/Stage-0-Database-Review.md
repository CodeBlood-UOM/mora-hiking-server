# Mora Hiking Club database review · Stage 0

Codeblood · IS 2901 · 15 December 2026

The brief and sections 7, 14 and 15 agree on all **42 tables** in `mora_hiking_club`. Phase 1 introduces 21 tables and the calculated `leaderboard` view. Phase 2 adds 21 tables. The first decision affecting a migration is the exact list for `media_items.media_type`.

| Module and owner | Phase 1 | Phase 2 | Columns | FK columns |
| --- | ---: | ---: | ---: | ---: |
| Registration · Dumindu | 4 | 1 | 33 | 6 |
| Membership · Sihari | 5 | 2 | 54 | 10 |
| Communication & Events · Sandun | 5 | 5 | 94 | 18 |
| Media & Marketing · Kavindu | 2 | 6 | 65 | 19 |
| Achievements & Awards · Member 5 | 5 | 7 | 79 | 21 |
| **Total** | **21** | **21** | **325** | **74** |

## Integration

Section 19 proposes `develop` for integration. Both repositories use `dev` for integration. Submit shared database changes from `feature/database-foundation` to `dev` for review. Reserve `main` for stable releases.

## Conflicts and gaps

| Finding | Proposed handling |
| --- | --- |
| The server README uses `mora_hiking`. Startup calls `create_all()` for four prototype tables. | Create a fresh `mora_hiking_club` through Compose and Alembic. Retire automatic schema creation. Keep any existing database separate pending a data mapping decision. |
| The server uses root-level `app/`, SQLAlchemy 2.1.9 and psycopg2. The brief requires `backend/app/`. | Move the existing package under `backend/` with one shared declarative base. Preserve the health endpoint and adapt the launch instructions. Use Python 3.12, SQLAlchemy 2.0 and psycopg 3. |
| Prototype `users.id`, scalar roles, `events.event_date`, `event_applications` and `gallery_items` conflict with section 7. Existing sample seeds, the pending auth branch and web types consume parts of that design. | Use section 7 identifiers and normalized roles. Adapt the seed script. Coordinate the user contract with the registration owner. An application needs an explicit mapping before it can count as participation. [Auth PR](https://github.com/DuminduYasith/mora-hiking-server/pull/1) |
| The brief abbreviates category fee and membership status. It also groups album and media checks together. | Check `membership_categories.membership_fee` and `memberships.membership_status`. Use `visibility` on albums and `media_type`, `publication_status` and `published_at` on items. |
| Sections 7 and 12 allow independent event and album links. An item can identify only one of them. | Keep individual nullable FKs plus the composite album/event FK for matching pairs. Clear only the deleted optional link. Limit public browsing to published items with explicit public visibility through an album. |
| Several statuses lack an actor or timestamp in section 7. | Require both fields where specified. Check existing send, response and publication times. Use the review row for achievement decisions. Enforce competition publication and entry/nomination authorization in the backend where audit fields are absent. |
| The two-hospital rule applies at publication, and simultaneous inserts could exceed the cap. | Serialize changes per event before counting in the constraint trigger. The backend checks for exactly two hospitals before publication. Scheduling alone sends zero notifications. |
| Optional audit actors, announcement sources and share targets need different deletion rules. | Restrict deletion of recorded actors and sole required sources. Use `SET NULL` on independent optional links and `CASCADE` on dependent children. Each announcement and share requires exactly one source. |
| Section 12 mentions duplicates by method or provider. The two payment tables have separate reference indexes. | Enforce uniqueness per method within each table. Confirm whether the club also needs duplicate detection across both payment streams. |
| The specification calls media share activities and ceremony invitations optional. Some workflow tests need Phase 2 tables. | Include both tables in Phase 2 per the brief. Test available scenarios in Phase 1 and all five workflows in Phase 2. Exclude Alembic bookkeeping from business table counts. |

## Proposed additions requiring approval

- **Phase 1 media values** — use `IMAGE` and `VIDEO` for the two types described in section 7.4. The specification supplies examples without an exhaustive list.
- **Phase 2 status lists** — reuse membership states for history, membership payment states for event payments, notification delivery states for email and subadmin copies, and event approval states for results and award winners. Both sharing tables need a list that distinguishes an attempt from confirmed success and failure. The exact share codes remain open.
- **Optional schema extensions** — uniform creation and update timestamps, missing approval and publication audit fields, a general audit log and granular permissions would expand section 7. The baseline uses `set_updated_at()` on `users`, `member_profiles`, `memberships` and `event_routes` only. Any extension requires separate approval.

## Section 20 decisions

CONFIRMED means the implementation brief fixes the choice. ASSUMED means the team, club or lecturer still needs to ratify the policy.

| # | Topic | Status | Working decision and reason |
| ---: | --- | --- | --- |
| 1 | Entities | CONFIRMED | Use the 42 section 7 tables, their exact column names and one view. The brief fixes the inventory. |
| 2 | Backend | CONFIRMED | Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic and psycopg 3. Run PostgreSQL 16 locally and test 15 and 16 for compatibility. |
| 3 | Roles | ASSUMED | Seed ADMIN, SUBADMIN and MEMBER. Offer AUTHORIZED_CLUB_REPRESENTATIVE as an optional role for delegated verification and confirmation. Keep hiking responsibilities event-specific. |
| 4 | Membership terms | ASSUMED | Seed Annual Membership, Life Membership and Undergraduate Access with 0.00 fees, unset durations and the label “PLACEHOLDER - confirm with club”. Block automatic eligibility until fees, renewal terms and durations are approved. |
| 5 | Payments | ASSUMED | Use manual verification for registration. Receipt upload records evidence only. Defer paid-event confirmation to Phase 2 so the demo cannot report an unverified payment as successful. |
| 6 | Activation | ASSUMED | Verify payment, confirm the account, then evaluate membership eligibility. Limit each user to one PENDING or ACTIVE membership across categories. Allow EXPIRED for past terms. |
| 7 | Participation | ASSUMED | Require a confirmed account and active membership at registration to implement the eligibility step in section 13. |
| 8 | Event timing | ASSUMED | Use five days before the event for payment cutoff. Propose two days before the event for email delivery. Confirm whether the second interval instead runs from verification. Keep timing in the backend. |
| 9 | Gallery | ASSUMED | Authorized admins upload. Public access requires PUBLISHED media in a PUBLIC album. Restrict unalbumed items until their visibility policy is agreed. |
| 10 | Sharing | ASSUMED | Start with manual sharing links. Record attempts separately because opening a share dialog gives no evidence of publication. |
| 11 | Voting | ASSUMED | One vote per eligible active member per competition, during the open window, for an approved entry in that competition. This follows the proposed voting policy. |
| 12 | Points and rank | ASSUMED | Use 10, 25 and 50 only in development for participation, summit and challenge. Sum ACTIVE entries on APPROVED achievements, exclude zero totals and apply all-time dense ranking so ties share a rank. |
| 13 | Awards | ASSUMED | Authorized nominators propose candidates and admins approve winners. Limit winners to one per nomination. Allow multiple winners per category pending club policy. Validate recipient ownership and approval before issuing recognition. |
| 14 | Certificates and invitations | ASSUMED | In Phase 2 retain private certificate references and one invitation per ceremony and user. This permits response tracking without duplicate invitations. |
| 15 | Storage and privacy | ASSUMED | Store private object keys, hash credentials and restrict PII access. Require explicit file size and type limits before enabling uploads. The club has yet to supply them. |
| 16 | Review scope | ASSUMED | Demonstrate the 21 Phase 1 tables and leaderboard. The 60% estimate describes functionality and needs lecturer confirmation. |

## Planned server tree

```text
server/
├── .env.example
├── docker-compose.yml
├── backend/
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   └── session.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── registration.py
│   │   │   ├── membership.py
│   │   │   ├── events.py
│   │   │   ├── media.py
│   │   │   └── achievements.py
│   │   └── seeds/
│   └── tests/db/
└── docs/database/
    ├── ERD.md
    ├── data_dictionary.md
    ├── constraint_matrix.md
    └── DECISIONS.md
```

Revision `0001` creates the shared timestamp function. Revisions `0002` through `0013` follow the twelve steps in section 14, ending with the view. Each subsequent revision adds one module group in dependency order.

| Revision | Phase 2 creation order |
| --- | --- |
| 0014 | password_reset_tokens |
| 0015 | membership_history, membership_notification_rules |
| 0016 | event_payments, participation_confirmation_requests, event_sessions, event_posts, event_post_shares |
| 0017 | award_ceremonies, award_categories, award_nominations, award_winners, appreciation_tokens, ceremony_schedule_items, ceremony_invitations |
| 0018 | competitions, competition_entries, votes, competition_results, winner_announcements, media_share_activities |

## Entity relationships

The overview shows the main connections across modules. Each module diagram labels links with the referencing columns. A circle marks an optional end, a bar marks one and a fork marks many. Solid lines identify children whose primary key includes the parent key. The leaderboard link shows a calculated row.

### Overview

```mermaid
erDiagram
    direction LR
    users ||..o{ memberships : "holds"
    memberships ||..o{ membership_fees : "owes"
    membership_fees ||..o{ membership_payments : "receives"
    users ||..o{ event_participants : "joins"
    events ||..o{ event_participants : "registers"
    event_participants ||..o{ event_payments : "pays"
    events |o..o{ gallery_albums : "features"
    gallery_albums |o..o{ media_items : "groups"
    users ||..o{ achievements : "claims"
    events |o..o{ achievements : "supports"
    achievements ||..o{ point_entries : "earns"
    users ||..o| leaderboard : "ranked when eligible"
    users ||..o{ competition_entries : "submits"
    competition_entries ||..o| competition_results : "places"
    users ||..o{ award_nominations : "receives"
    award_nominations ||..o| award_winners : "wins"
    competition_results |o..o{ winner_announcements : "featured result"
    award_winners |o..o{ winner_announcements : "featured award"
```

### Registration · Dumindu

`user_roles` has a composite primary key. A confirmed account requires `confirmed_by` and `confirmed_at`.

```mermaid
erDiagram
    direction LR
    users |o..o{ users : "confirmed_by"
    users ||--o{ user_roles : "user_id"
    roles ||--o{ user_roles : "role_id"
    users ||..o{ password_reset_tokens : "user_id"
    membership_fees ||..o{ membership_payments : "fee_id"
    users |o..o{ membership_payments : "verified_by"
```

### Membership · Sihari

`member_profiles.user_id` is both the primary key and the link to `users`. A fee can have multiple payment attempts.

```mermaid
erDiagram
    direction LR
    users ||--o| member_profiles : "user_id"
    users ||..o{ memberships : "user_id"
    membership_categories ||..o{ memberships : "category_id"
    memberships ||..o{ membership_fees : "membership_id"
    memberships ||..o{ membership_history : "membership_id"
    users |o..o{ membership_history : "changed_by"
    users ||..o{ notifications : "user_id"
    memberships |o..o{ notifications : "membership_id"
    membership_fees |o..o{ notifications : "fee_id"
    membership_categories ||..o{ membership_notification_rules : "category_id"
```

### Communication & Events · Sandun

A confirmation request references an event payment. Payment verification and email delivery have independent statuses.

```mermaid
erDiagram
    direction LR
    users ||..o{ events : "created_by"
    users |o..o{ events : "approved_by"
    events ||..o{ event_routes : "event_id"
    users |o..o{ event_routes : "selected_by"
    events ||..o{ event_participants : "event_id"
    users ||..o{ event_participants : "user_id"
    events ||..o{ event_contacts : "event_id"
    users |o..o{ event_contacts : "user_id"
    events ||..o{ hospital_contacts : "event_id"
    event_participants ||..o{ event_payments : "participation_id"
    users |o..o{ event_payments : "verified_by"
    event_payments ||..o{ participation_confirmation_requests : "payment_id"
    users |o..o{ participation_confirmation_requests : "handled_by"
    events ||..o{ event_sessions : "event_id"
    events ||..o{ event_posts : "event_id"
    users ||..o{ event_posts : "author_id"
    event_posts ||..o{ event_post_shares : "post_id"
    users ||..o{ event_post_shares : "shared_by"
```

### Media & Marketing · Kavindu

`competition_result_id` references `competition_results.result_id`. A composite vote key prevents an entry from another competition. Each announcement identifies one approved source, and each share identifies one item or announcement.

```mermaid
erDiagram
    direction LR
    events |o..o{ gallery_albums : "event_id"
    users ||..o{ gallery_albums : "created_by"
    gallery_albums |o..o{ media_items : "album_id"
    gallery_albums |o..o{ media_items : "album_id, event_id"
    events |o..o{ media_items : "event_id"
    users ||..o{ media_items : "uploaded_by"
    users ||..o{ competitions : "created_by"
    competitions ||..o{ competition_entries : "competition_id"
    users ||..o{ competition_entries : "user_id"
    competitions ||..o{ votes : "competition_id"
    competition_entries ||..o{ votes : "competition_id, entry_id"
    users ||..o{ votes : "voter_id"
    competition_entries ||..o| competition_results : "entry_id"
    users |o..o{ competition_results : "approved_by"
    award_winners |o..o{ winner_announcements : "winner_id"
    competition_results |o..o{ winner_announcements : "competition_result_id"
    users ||..o{ winner_announcements : "author_id"
    media_items |o..o{ media_share_activities : "media_id"
    winner_announcements |o..o{ media_share_activities : "announcement_id"
    users |o..o{ media_share_activities : "shared_by"
```

### Achievements & Awards · Member 5

The composite achievement link binds the recipient to the owner. The backend checks winner ownership through the nomination. The view returns `user_id`, `full_name`, `total_points` and `rank` from `users`, `achievements` and `point_entries`.

```mermaid
erDiagram
    direction LR
    users ||..o{ achievements : "user_id"
    events |o..o{ achievements : "event_id"
    achievements ||..o{ achievement_evidence : "achievement_id"
    achievements ||..o{ achievement_reviews : "achievement_id"
    users ||..o{ achievement_reviews : "reviewer_id"
    achievements ||..o{ point_entries : "achievement_id"
    point_rules ||..o{ point_entries : "rule_id"
    users ||..o{ award_ceremonies : "created_by"
    award_ceremonies ||..o{ award_categories : "ceremony_id"
    award_categories ||..o{ award_nominations : "award_category_id"
    users ||..o{ award_nominations : "user_id"
    users ||..o{ award_nominations : "nominated_by"
    award_nominations ||..o| award_winners : "nomination_id"
    users |o..o{ award_winners : "approved_by"
    users ||..o{ appreciation_tokens : "user_id"
    achievements |o..o{ appreciation_tokens : "achievement_id, user_id"
    award_winners |o..o{ appreciation_tokens : "winner_id"
    users ||..o{ appreciation_tokens : "issued_by"
    award_ceremonies ||..o{ ceremony_schedule_items : "ceremony_id"
    award_ceremonies ||..o{ ceremony_invitations : "ceremony_id"
    users ||..o{ ceremony_invitations : "user_id"
    users ||..o| leaderboard : "calculated by user_id"
```

## Check a local PostgreSQL installation

Run the read-only inventory from the server repository root with a role that can connect to the project databases.

```sh
psql -X -v ON_ERROR_STOP=1 -h localhost -p 5432 -U postgres -d postgres -f scripts/Check-PostgreSQL.sql
```

The script lists the prototype tables in `mora_hiking` and compares the public tables in `mora_hiking_club` with the phase lists. A missing database appears as `Missing`. During Phase 1, expect 21 Phase 2 tables to show as missing. Both phases require one ordinary `leaderboard` view. Alembic's version table is excluded from the count.

This inventory checks object names and counts. The implementation stages cover column types, constraints, migration round trips, pytest and `alembic check`.

## Open questions

1. Are `IMAGE` and `VIDEO` the complete Phase 1 media types?
2. Does the existing prototype database contain records that the club needs to import?
3. Before Phase 2, which sharing outcomes and exact timing rules should apply, and which of the assumed policies require changes?
