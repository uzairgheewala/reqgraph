from __future__ import annotations

import json
from datetime import date

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from pydantic import ValidationError

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName, build_allocation_problem
from reqgraph.audit import replay_audit, run_audit
from reqgraph.benchmarking import BenchmarkReport, compare_benchmark_reports
from reqgraph.compatibility import (
    build_compatibility_manifest,
    compare_schema_registries,
)
from reqgraph.certificates import AuditCertificate, compare_certificates
from reqgraph.compiler import compile_program, parse_document
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import AcademicPolicySet, EvidenceSnapshot
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.exceptions import ExceptionSetVersion, apply_exception_set
from reqgraph.explanations import ExplanationAudience, ExplanationGraph, project_explanation
from reqgraph.policies import PolicyStack, resolve_policy_stack
from reqgraph.runtime import ExecutionRequest, ExecutionStatus
from reqgraph.schemas import get_schema, schema_registry
from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
)
from reqgraph_scenarios.corpus import builtin_corpus
from reqgraph_scenarios.coverage import build_coverage_ledger, plan_coverage
from reqgraph_scenarios.diffing import compare_scenario_executions
from reqgraph_scenarios.enumeration import enumerate_bounded_universe
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.materialize import materialize_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseSpec,
    GeneratorSpec,
    ScenarioSpec,
    ShrinkRequest,
    TransformationRequest,
)
from reqgraph_scenarios.registry import family_registry
from reqgraph_scenarios.schemas import get_scenario_schema, scenario_schema_registry
from reqgraph_scenarios.shrinking import shrink_scenario
from reqgraph_scenarios.transformations import transform_scenario
from reqgraph.solvers.service import backend_support, compare_program, solve_program
from reqgraph.temporal import TemporalContext
from reqgraph.version import SCHEMA_VERSION, __version__

from api.runtime import get_execution_manager


def _json(model, status=200):
    return JsonResponse(
        model.model_dump(mode="json", exclude_none=True),
        status=status,
        safe=False,
    )


def _body(request: HttpRequest):
    try:
        return json.loads(request.body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON body: {exc}") from exc


def _program_from_body(body):
    if "program" in body:
        return body["program"], ()
    source = body.get("source", "")
    parsed = parse_document(source, body.get("format", "yaml"), body.get("source_name", "<api>"))
    return parsed.data, parsed.diagnostics


def _context(body) -> TemporalContext:
    data = body.get("context") or {}
    if body.get("as_of") and "as_of" not in data:
        data = {**data, "as_of": body["as_of"]}
    if not data:
        return TemporalContext()
    if isinstance(data.get("as_of"), str):
        data = {**data, "as_of": date.fromisoformat(data["as_of"])}
    return TemporalContext.model_validate(data)


def _semantic_inputs(body):
    policies = AcademicPolicySet.model_validate(body.get("policies", {}))
    stack = (
        PolicyStack.model_validate(body["policy_stack"])
        if body.get("policy_stack")
        else None
    )
    exceptions = (
        ExceptionSetVersion.model_validate(body["exceptions"])
        if body.get("exceptions")
        else None
    )
    return policies, stack, exceptions, _context(body)


def health(request):
    return JsonResponse({"status": "ok"})


def version(request):
    return JsonResponse({"version": __version__, "schema_version": SCHEMA_VERSION})


def schemas(request):
    return JsonResponse({**schema_registry(), **scenario_schema_registry()})


def schema_detail(request, name):
    schema = get_schema(name) or get_scenario_schema(name)
    if schema is None:
        return JsonResponse({"error": "unknown_schema", "name": name}, status=404)
    return JsonResponse(schema)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def validate_program(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {
                    "status": "invalid",
                    "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics],
                },
                status=422,
            )
        result = compile_program(program)
        payload = result.model_dump(mode="json", exclude_none=True)
        payload["normalized_program"] = None
        return JsonResponse(payload, status=200 if result.normalized_program else 422)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def compile_program_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {
                    "status": "invalid",
                    "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics],
                },
                status=422,
            )
        result = compile_program(program)
        return _json(result, 200 if result.normalized_program else 422)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def resolve_policies_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        policies, stack, _exceptions, context = _semantic_inputs(body)
        return _json(resolve_policy_stack(stack, context, policies))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def apply_exceptions_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid", "diagnostics": [d.model_dump(mode="json") for d in diagnostics]},
                status=422,
            )
        compiled = compile_program(program)
        if compiled.normalized_program is None:
            return _json(compiled, 422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        exceptions = ExceptionSetVersion.model_validate(body.get("exceptions", {}))
        return _json(
            apply_exception_set(compiled.normalized_program, evidence, exceptions, _context(body))
        )
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def eligibility_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]},
                status=422,
            )
        compiled = compile_program(program)
        if compiled.normalized_program is None:
            return _json(compiled, 422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        resolution = resolve_policy_stack(stack, context, policies)
        overlay = apply_exception_set(compiled.normalized_program, evidence, exceptions, context)
        effective = compile_program(overlay.effective_program)
        if effective.normalized_program is None:
            return _json(effective, 422)
        return _json(
            build_eligibility_graph(
                effective.normalized_program,
                overlay.effective_evidence,
                resolution.effective_policy,
                overlay,
                context,
            )
        )
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def evaluate_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]},
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        result = evaluate_program(
            program,
            evidence,
            policies,
            policy_stack=stack,
            exceptions=exceptions,
            context=context,
        )
        return _json(result, 200 if result.status.value != "invalid_program" else 422)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def allocation_problem_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]},
                status=422,
            )
        compiled = compile_program(program)
        if compiled.normalized_program is None:
            return _json(compiled, 422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        resolution = resolve_policy_stack(stack, context, policies)
        overlay = apply_exception_set(compiled.normalized_program, evidence, exceptions, context)
        effective = compile_program(overlay.effective_program)
        if effective.normalized_program is None:
            return _json(effective, 422)
        graph = build_eligibility_graph(
            effective.normalized_program,
            overlay.effective_evidence,
            resolution.effective_policy,
            overlay,
            context,
        )
        problem = build_allocation_problem(effective.normalized_program, graph, overlay)
        payload = problem.model_dump(mode="json", exclude_none=True)
        payload["backend_support"] = {
            name: assessment.model_dump(mode="json", exclude_none=True)
            for name, assessment in backend_support(problem).items()
        }
        return JsonResponse(payload)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def solve_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]},
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        result = solve_program(
            program,
            evidence,
            policies,
            backend=SolverBackendName(body.get("backend", "auto")),
            objective=ObjectiveProfile.model_validate(body.get("objective", {})),
            limits=SolveLimits.model_validate(body.get("limits", {})),
            policy_stack=stack,
            exceptions=exceptions,
            context=context,
        )
        return _json(result, 422 if result.status.value == "invalid_program" else 200)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def compare_solvers_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, parse_diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]},
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        backends = tuple(
            SolverBackendName(value)
            for value in body.get("backends", ["greedy", "exhaustive", "matching", "cp_sat"])
        )
        result = compare_program(
            program,
            evidence,
            policies,
            backends=backends,
            objective=ObjectiveProfile.model_validate(body.get("objective", {})),
            limits=SolveLimits.model_validate(body.get("limits", {})),
            policy_stack=stack,
            exceptions=exceptions,
            context=context,
        )
        return _json(result, 200 if result.comparison is not None else 422)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def run_audit_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in diagnostics]},
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, context = _semantic_inputs(body)
        result = run_audit(
            program,
            evidence,
            policies,
            policy_stack=stack,
            exceptions=exceptions,
            context=context,
            backend=SolverBackendName(body.get("backend", "auto")),
            objective=ObjectiveProfile.model_validate(body.get("objective", {})),
            limits=SolveLimits.model_validate(body.get("limits", {})),
        )
        return _json(result, 422 if result.status.value == "invalid_program" else 200)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def replay_audit_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        program, diagnostics = _program_from_body(body)
        if program is None:
            return JsonResponse(
                {"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in diagnostics]},
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies, stack, exceptions, _context_value = _semantic_inputs(body)
        result = replay_audit(
            AuditCertificate.model_validate(body["certificate"]),
            program,
            evidence,
            policies,
            policy_stack=stack,
            exceptions=exceptions,
            backend=SolverBackendName(body.get("backend", "auto")),
        )
        return _json(result)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def compare_certificates_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        return _json(
            compare_certificates(
                AuditCertificate.model_validate(body["left"]),
                AuditCertificate.model_validate(body["right"]),
            )
        )
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def project_explanation_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        return _json(
            project_explanation(
                ExplanationGraph.model_validate(body["explanation_graph"]),
                ExplanationAudience(body.get("audience", "student")),
            )
        )
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@require_http_methods(["GET"])
def scenario_families_view(request):
    return JsonResponse(
        [item.model_dump(mode="json", exclude_none=True) for item in family_registry()],
        safe=False,
    )


@require_http_methods(["GET"])
def scenario_corpus_view(request):
    return JsonResponse(
        {"scenarios": [item.model_dump(mode="json", exclude_none=True) for item in builtin_corpus()]}
    )


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def materialize_scenario_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        scenario = ScenarioSpec.model_validate(body.get("scenario", body))
        return _json(materialize_scenario(scenario))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def execute_scenario_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        scenario = ScenarioSpec.model_validate(body.get("scenario", body))
        return _json(execute_scenario(scenario))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def generate_scenario_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        return _json(generate_scenario(GeneratorSpec.model_validate(body.get("generator", body))))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def transform_scenario_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        payload = TransformationRequest.model_validate(_body(request))
        return _json(transform_scenario(payload.scenario, payload.transformation))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def shrink_scenario_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        return _json(shrink_scenario(ShrinkRequest.model_validate(_body(request))))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def diff_scenarios_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        left = execute_scenario(ScenarioSpec.model_validate(body["left"]))
        right = execute_scenario(ScenarioSpec.model_validate(body["right"]))
        return _json(compare_scenario_executions(left, right))
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def coverage_ledger_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        scenarios = tuple(ScenarioSpec.model_validate(item) for item in body.get("scenarios", []))
        executions = tuple(execute_scenario(item) for item in scenarios)
        return _json(build_coverage_ledger(executions))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def coverage_plan_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        scenarios = tuple(ScenarioSpec.model_validate(item) for item in body.get("scenarios", []))
        executions = tuple(execute_scenario(item) for item in scenarios)
        ledger = build_coverage_ledger(executions)
        return _json(plan_coverage(ledger))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def enumerate_universe_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        return _json(enumerate_bounded_universe(BoundedUniverseSpec.model_validate(body.get("spec", body))))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def run_benchmark_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        spec = ScenarioBenchmarkSuiteSpec.model_validate(body.get("spec", body))
        return _json(run_scenario_benchmark_suite(spec))
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def compare_benchmarks_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        result = compare_benchmark_reports(
            BenchmarkReport.model_validate(body["baseline"]),
            BenchmarkReport.model_validate(body["candidate"]),
            threshold_percent=float(body.get("threshold_percent", 20.0)),
        )
        return _json(result)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@require_http_methods(["GET"])
def compatibility_manifest_view(request):
    registry = {**schema_registry(), **scenario_schema_registry()}
    return _json(build_compatibility_manifest(registry))


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def compatibility_report_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        current = {**schema_registry(), **scenario_schema_registry()}
        baseline = body.get("baseline", {})
        candidate = body.get("candidate", current)
        return _json(
            compare_schema_registries(
                baseline,
                candidate,
                baseline_version=body.get("baseline_version"),
                candidate_version=body.get("candidate_version", __version__),
            )
        )
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def submit_operation_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        operation = ExecutionRequest.model_validate(_body(request))
        job, created = get_execution_manager().submit(operation)
        payload = job.model_dump(mode="json", exclude_none=True)
        payload["created"] = created
        return JsonResponse(payload, status=202 if created else 200)
    except (ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@require_http_methods(["GET"])
def list_operations_view(request):
    status_value = request.GET.get("status")
    try:
        status = ExecutionStatus(status_value) if status_value else None
        limit = int(request.GET.get("limit", "100"))
        jobs = get_execution_manager().store.list_jobs(status=status, limit=limit)
        return JsonResponse(
            {"jobs": [item.model_dump(mode="json", exclude_none=True) for item in jobs]}
        )
    except (ValueError, TypeError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)


@require_http_methods(["GET"])
def operation_detail_view(request, job_id):
    job = get_execution_manager().store.get_job(job_id)
    if job is None:
        return JsonResponse({"error": "unknown_job", "job_id": job_id}, status=404)
    return _json(job)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def cancel_operation_view(request, job_id):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        return _json(get_execution_manager().cancel(job_id))
    except KeyError:
        return JsonResponse({"error": "unknown_job", "job_id": job_id}, status=404)


@require_http_methods(["GET"])
def operation_artifacts_view(request, job_id):
    job = get_execution_manager().store.get_job(job_id)
    if job is None:
        return JsonResponse({"error": "unknown_job", "job_id": job_id}, status=404)
    artifacts = get_execution_manager().store.list_artifacts(job_id)
    return JsonResponse(
        {"artifacts": [item.model_dump(mode="json", exclude_none=True) for item in artifacts]}
    )


@require_http_methods(["GET"])
def artifact_detail_view(request, artifact_id):
    artifact = get_execution_manager().store.get_artifact(artifact_id)
    if artifact is None:
        return JsonResponse(
            {"error": "unknown_artifact", "artifact_id": artifact_id},
            status=404,
        )
    return _json(artifact)
