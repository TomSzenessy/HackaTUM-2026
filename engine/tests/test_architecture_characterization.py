"""Characterization of rule violations on resolved edges (#39).

Pins what the engine reports per edge and per graph before and after the split into
actual graph -> intended architecture -> comparison. Only `_analyze` may change with the
refactor; the fixtures and the expected values must not.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.filters import discover_source_files
from engine.parser import parse_source_file

J = "src/main/java/org/app"
T = "src/test/java/org/app/arch"

ARCHUNIT_BASE = (
    'abstract class AbstractArchitectureTest { protected static final String APP_PACKAGE = "org.app"; }\n'
)
MODULE_ACCESS_BASE = (
    "public abstract class AbstractModuleAccessArchitectureTest {\n"
    "  void check() { if (resideOutsideOfPackage(getModuleWithSubpackage()).test(o)) {\n"
    "    resideInAnyPackage(getModuleApiSubpackage(), getModuleDomainSubpackage(), getModuleDtoSubpackage()); } }\n}\n"
)

FIXTURES: dict[str, dict[str, str]] = {
    # Declared ArchUnit + Module-API rules on top of a layered layout: covers priority (ArchUnit over
    # layer), module-API with an ignored class, a pure layer violation, and a clean edge.
    "java_declared": {
        f"{J}/exam/service/ExamService.java": "package org.app.exam.service;\nclass ExamService {}\n",
        f"{J}/exam/api/ExamApi.java": "package org.app.exam.api;\nclass ExamApi {}\n",
        f"{J}/exam/config/ExamApiNotPresentException.java": (
            "package org.app.exam.config;\nclass ExamApiNotPresentException {}\n"
        ),
        f"{J}/quiz/service/QuizService.java": (
            "package org.app.quiz.service;\n"
            "import org.app.exam.service.ExamService;\n"
            "import org.app.exam.api.ExamApi;\n"
            "import org.app.exam.config.ExamApiNotPresentException;\n"
            "class QuizService {}\n"
        ),
        f"{J}/core/web/CourseResource.java": "package org.app.core.web;\nclass CourseResource {}\n",
        f"{J}/core/repository/CourseRepository.java": (
            "package org.app.core.repository;\n"
            "import org.app.core.web.CourseResource;\n"
            "import org.app.core.service.CourseService;\n"
            "class CourseRepository {}\n"
        ),
        f"{J}/core/service/CourseService.java": (
            "package org.app.core.service;\nimport org.app.core.domain.Course;\nclass CourseService {}\n"
        ),
        f"{J}/core/domain/Course.java": "package org.app.core.domain;\nclass Course {}\n",
        f"{T}/AbstractArchitectureTest.java": ARCHUNIT_BASE,
        f"{T}/AbstractModuleAccessArchitectureTest.java": MODULE_ACCESS_BASE,
        f"{T}/ExamApiArchitectureTest.java": (
            "import org.app.exam.config.ExamApiNotPresentException;\n"
            "class ExamApiArchitectureTest extends AbstractModuleAccessArchitectureTest {\n"
            '  public String getModulePackage() { return APP_PACKAGE + ".exam"; }\n'
            "  protected Set<Class<?>> getIgnoredClasses() {\n"
            "    return Set.of(ExamApiNotPresentException.class); }\n}\n"
        ),
        f"{T}/LayerArchitectureTest.java": (
            "class LayerArchitectureTest {\n"
            "  @ArchTest static final ArchRule r = noClasses().that().resideInAPackage(\"..repository..\")\n"
            "    .should().dependOnClassesThat().resideInAPackage(\"..web..\");\n}\n"
        ),
    },
    # Layered layout, no declared rules: layer rules apply on their own.
    "java_layered": {
        f"{J}/web/UserResource.java": "package org.app.web;\nimport org.app.service.UserService;\nclass UserResource {}\n",
        f"{J}/service/UserService.java": (
            "package org.app.service;\nimport org.app.repository.UserRepository;\nclass UserService {}\n"
        ),
        f"{J}/repository/UserRepository.java": (
            "package org.app.repository;\nimport org.app.service.UserService;\nimport org.app.domain.User;\n"
            "class UserRepository {}\n"
        ),
        f"{J}/domain/User.java": "package org.app.domain;\nimport org.app.web.UserResource;\nclass User {}\n",
    },
    # Only one core layer: no layered convention, so no layer violations even for domain -> service.
    "java_unlayered": {
        f"{J}/model/Thing.java": "package org.app.model;\nimport org.app.tools.Helper;\nclass Thing {}\n",
        f"{J}/tools/Helper.java": "package org.app.tools;\nimport org.app.model.Thing;\nclass Helper {}\n",
    },
    # TypeScript: client -> client imports, no declared rules.
    "ts": {
        "src/main/webapp/app/course/course.component.ts": (
            "import { CourseService } from './course.service';\nimport { Util } from 'app/shared/util';\n"
        ),
        "src/main/webapp/app/course/course.service.ts": "export class CourseService {}\n",
        "src/main/webapp/app/shared/util.ts": "import { CourseService } from 'app/course/course.service';\n",
    },
}


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _analyze(repo: Path):
    """The pipeline as the CLI entry points run it; the only part allowed to change in #39."""
    from engine.graph import build_dependency_graph
    from engine.parser import extract_archunit_rules, extract_module_api_rules

    archunit: list[Path] = []
    parsed = [parse_source_file(sf) for sf in discover_source_files(repo, archunit_out=archunit)]
    return build_dependency_graph(
        parsed,
        archunit_rules=extract_archunit_rules(archunit, repo),
        module_api_rules=extract_module_api_rules(archunit, repo),
    )


def _snapshot(graph) -> dict:
    def row(e):
        return (e.source_file, e.target_file, e.edge_type, e.is_layer_violation, e.is_archunit_violation, e.rule_violated)

    return {
        "edges": sorted(row(e) for e in graph.edges),
        "layer_violations": sorted((e.source_file, e.target_file) for e in graph.layer_violations),
        "archunit_violations": sorted((e.source_file, e.target_file) for e in graph.archunit_violations),
        "layered_convention": graph.layered_convention,
        "has_declared_rules": graph.has_declared_rules,
    }


# Captured from the engine before #39; never regenerate to make a refactor pass.
EXPECTED: dict[str, dict] = {'java_declared': {'archunit_violations': [('src/main/java/org/app/core/repository/CourseRepository.java',
                                            'src/main/java/org/app/core/web/CourseResource.java'),
                                           ('src/main/java/org/app/quiz/service/QuizService.java',
                                            'src/main/java/org/app/exam/service/ExamService.java')],
                   'edges': [('src/main/java/org/app/core/repository/CourseRepository.java',
                              'src/main/java/org/app/core/service/CourseService.java',
                              'layer_violation',
                              True,
                              False,
                              'no-repository-to-service: Repository layer must not depend on service layer.'),
                             ('src/main/java/org/app/core/repository/CourseRepository.java',
                              'src/main/java/org/app/core/web/CourseResource.java',
                              'archunit_violation',
                              True,
                              True,
                              'archunit:LayerArchitectureTest#1: repository must not depend on web'),
                             ('src/main/java/org/app/core/service/CourseService.java',
                              'src/main/java/org/app/core/domain/Course.java',
                              'import',
                              False,
                              False,
                              None),
                             ('src/main/java/org/app/quiz/service/QuizService.java',
                              'src/main/java/org/app/exam/api/ExamApi.java',
                              'import',
                              False,
                              False,
                              None),
                             ('src/main/java/org/app/quiz/service/QuizService.java',
                              'src/main/java/org/app/exam/config/ExamApiNotPresentException.java',
                              'import',
                              False,
                              False,
                              None),
                             ('src/main/java/org/app/quiz/service/QuizService.java',
                              'src/main/java/org/app/exam/service/ExamService.java',
                              'archunit_violation',
                              False,
                              True,
                              'archunit:module-api(exam) '
                              'src/test/java/org/app/arch/ExamApiArchitectureTest.java:3: outside code may '
                              'only use org.app.exam.{api/domain/dto}')],
                   'has_declared_rules': True,
                   'layer_violations': [('src/main/java/org/app/core/repository/CourseRepository.java',
                                         'src/main/java/org/app/core/service/CourseService.java'),
                                        ('src/main/java/org/app/core/repository/CourseRepository.java',
                                         'src/main/java/org/app/core/web/CourseResource.java')],
                   'layered_convention': True},
 'java_layered': {'archunit_violations': [],
                  'edges': [('src/main/java/org/app/domain/User.java',
                             'src/main/java/org/app/web/UserResource.java',
                             'layer_violation',
                             True,
                             False,
                             'no-domain-to-web: Domain model must not depend on web/controller layer.'),
                            ('src/main/java/org/app/repository/UserRepository.java',
                             'src/main/java/org/app/domain/User.java',
                             'import',
                             False,
                             False,
                             None),
                            ('src/main/java/org/app/repository/UserRepository.java',
                             'src/main/java/org/app/service/UserService.java',
                             'layer_violation',
                             True,
                             False,
                             'no-repository-to-service: Repository layer must not depend on service layer.'),
                            ('src/main/java/org/app/service/UserService.java',
                             'src/main/java/org/app/repository/UserRepository.java',
                             'import',
                             False,
                             False,
                             None),
                            ('src/main/java/org/app/web/UserResource.java',
                             'src/main/java/org/app/service/UserService.java',
                             'import',
                             False,
                             False,
                             None)],
                  'has_declared_rules': False,
                  'layer_violations': [('src/main/java/org/app/domain/User.java',
                                        'src/main/java/org/app/web/UserResource.java'),
                                       ('src/main/java/org/app/repository/UserRepository.java',
                                        'src/main/java/org/app/service/UserService.java')],
                  'layered_convention': True},
 'java_unlayered': {'archunit_violations': [],
                    'edges': [('src/main/java/org/app/model/Thing.java',
                               'src/main/java/org/app/tools/Helper.java',
                               'import',
                               False,
                               False,
                               None),
                              ('src/main/java/org/app/tools/Helper.java',
                               'src/main/java/org/app/model/Thing.java',
                               'import',
                               False,
                               False,
                               None)],
                    'has_declared_rules': False,
                    'layer_violations': [],
                    'layered_convention': False},
 'ts': {'archunit_violations': [],
        'edges': [('src/main/webapp/app/course/course.component.ts',
                   'src/main/webapp/app/course/course.service.ts',
                   'import',
                   False,
                   False,
                   None),
                  ('src/main/webapp/app/course/course.component.ts',
                   'src/main/webapp/app/shared/util.ts',
                   'import',
                   False,
                   False,
                   None),
                  ('src/main/webapp/app/shared/util.ts',
                   'src/main/webapp/app/course/course.service.ts',
                   'import',
                   False,
                   False,
                   None)],
        'has_declared_rules': False,
        'layer_violations': [],
        'layered_convention': False}}



@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_rule_violations_are_unchanged(tmp_path: Path, name: str) -> None:
    _write(tmp_path, FIXTURES[name])
    assert _snapshot(_analyze(tmp_path)) == EXPECTED[name]
