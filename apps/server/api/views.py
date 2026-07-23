from __future__ import annotations

import json
from datetime import date

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from pydantic import ValidationError

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName, build_allocation_problem
from reqgraph.audit import replay_audit, run_audit
from reqgraph.certificates import AuditCertificate, compare_certificates
from reqgraph.compiler import compile_program, parse_document
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import AcademicPolicySet, EvidenceSnapshot
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.exceptions import ExceptionSetVersion, apply_exception_set
from reqgraph.explanations import ExplanationAudience, ExplanationGraph, project_explanation
from reqgraph.policies import PolicyStack, resolve_policy_stack
from reqgraph.schemas import get_schema, schema_registry
from reqgraph.solvers.service import backend_support, compare_program, solve_program
from reqgraph.temporal import TemporalContext
from reqgraph.version import SCHEMA_VERSION, __version__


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
    return JsonResponse(schema_registry())


def schema_detail(request, name):
    schema = get_schema(name)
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
