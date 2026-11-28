"""#41: file and module zones (Frontend, API, Business logic, Data) from real paths of the three repositories."""

from __future__ import annotations

import pytest

from engine.zones import file_zone, module_zones, ui_layer

CASES = [
    # cal.com
    ("apps/api/v2/src/modules/bookings/bookings.service.ts", "client", "typescript", "controller"),
    ("packages/trpc/server/routers/viewer/bookings/get.handler.ts", "client", "typescript", "controller"),
    ("packages/prisma/schema.ts", "client", "typescript", "repository"),
    ("packages/lib/server/getUser.ts", "client", "typescript", "service"),
    ("packages/features/bookings/lib/handleNewBooking.ts", "client", "typescript", "service"),
    ("packages/features/bookings/components/BookingList.tsx", "client", "tsx", "frontend"),
    ("apps/web/modules/bookings/views/bookings-view.tsx", "client", "tsx", "frontend"),
    ("apps/web/pages/api/book/event.ts", "client", "typescript", "controller"),
    ("packages/ui/components/button/Button.tsx", "client", "tsx", "frontend"),
    ("packages/dayjs/index.ts", "client", "typescript", "frontend"),  # no rule: the client default
    # Artemis: webapp always wins, Java keeps the engine layer mapping
    ("src/main/webapp/app/exam/services/exam.service.ts", "client", "typescript", "frontend"),
    ("src/main/webapp/app/core/api/client.ts", "client", "typescript", "frontend"),
    ("src/main/java/de/tum/cit/aet/artemis/exam/web/ExamResource.java", "web", "java", "controller"),
    ("src/main/java/de/tum/cit/aet/artemis/exam/service/ExamService.java", "service", "java", "service"),
    ("src/main/java/de/tum/cit/aet/artemis/exam/repository/ExamRepository.java", "repository", "java", "repository"),
    ("src/main/java/de/tum/cit/aet/artemis/exam/domain/Exam.java", "domain", "java", "repository"),
    # keycloak
    ("js/apps/admin-ui/src/clients/ClientDetails.tsx", "client", "tsx", "frontend"),
    ("js/libs/keycloak-admin-client/src/client.ts", "client", "typescript", "frontend"),
]


@pytest.mark.parametrize(("path", "layer", "language", "zone"), CASES)
def test_file_zone(path: str, layer: str, language: str, zone: str) -> None:
    assert file_zone(path, layer, language) == zone


def test_module_zone_is_the_largest_loc_not_the_file_count() -> None:
    rows = [
        ("web:packages/lib", "packages/lib/a.ts", "client", "typescript", 900),
        ("web:packages/lib", "packages/lib/b.tsx", "client", "tsx", 100),
        ("web:packages/lib", "packages/lib/c.tsx", "client", "tsx", 100),
        ("web:apps/web", "apps/web/p.tsx", "client", "tsx", 10),
    ]
    assert module_zones(rows) == {"web:packages/lib": "service", "web:apps/web": "frontend"}


def test_folded_modules_keep_the_pre_zone_layer() -> None:
    assert ui_layer("client", "typescript") == "frontend"
    assert ui_layer("domain", "java") == "repository"
    assert ui_layer("unknown", "java") == "service"
