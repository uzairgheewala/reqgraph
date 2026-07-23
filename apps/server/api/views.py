from __future__ import annotations

import json

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from pydantic import ValidationError

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName, build_allocation_problem
from reqgraph.compiler import compile_program, parse_document
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.schemas import get_schema, schema_registry
from reqgraph.solvers.service import backend_support, compare_program, solve_program
from reqgraph.version import SCHEMA_VERSION, __version__


def _json(model, status=200):
    return JsonResponse(model.model_dump(mode="json", exclude_none=True), status=status, safe=False)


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
            return JsonResponse({"status": "invalid", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]}, status=422)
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
            return JsonResponse({"status": "invalid", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]}, status=422)
        result = compile_program(program)
        return _json(result, 200 if result.normalized_program else 422)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def eligibility_view(request):
    if request.method == "OPTIONS":
        return JsonResponse({})
    try:
        body = _body(request)
        compiled = compile_program(body["program"])
        if compiled.normalized_program is None:
            return _json(compiled, 422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies = EvidencePolicySet.model_validate(body.get("policies", {}))
        return _json(build_eligibility_graph(compiled.normalized_program, evidence, policies))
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
            return JsonResponse({"status": "invalid_program", "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics]}, status=422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies = EvidencePolicySet.model_validate(body.get("policies", {}))
        result = evaluate_program(program, evidence, policies)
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
                {
                    "status": "invalid",
                    "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics],
                },
                status=422,
            )
        compiled = compile_program(program)
        if compiled.normalized_program is None:
            return _json(compiled, 422)
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies = EvidencePolicySet.model_validate(body.get("policies", {}))
        graph = build_eligibility_graph(compiled.normalized_program, evidence, policies)
        problem = build_allocation_problem(compiled.normalized_program, graph)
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
                {
                    "status": "invalid_program",
                    "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics],
                },
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies = EvidencePolicySet.model_validate(body.get("policies", {}))
        objective = ObjectiveProfile.model_validate(body.get("objective", {}))
        limits = SolveLimits.model_validate(body.get("limits", {}))
        backend = SolverBackendName(body.get("backend", "auto"))
        result = solve_program(
            program,
            evidence,
            policies,
            backend=backend,
            objective=objective,
            limits=limits,
        )
        status = 422 if result.status.value == "invalid_program" else 200
        return _json(result, status)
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
                {
                    "status": "invalid_program",
                    "diagnostics": [d.model_dump(mode="json") for d in parse_diagnostics],
                },
                status=422,
            )
        evidence = EvidenceSnapshot.model_validate(body["evidence"])
        policies = EvidencePolicySet.model_validate(body.get("policies", {}))
        objective = ObjectiveProfile.model_validate(body.get("objective", {}))
        limits = SolveLimits.model_validate(body.get("limits", {}))
        backend_values = body.get(
            "backends",
            ["greedy", "exhaustive", "matching", "cp_sat"],
        )
        backends = tuple(SolverBackendName(value) for value in backend_values)
        result = compare_program(
            program,
            evidence,
            policies,
            backends=backends,
            objective=objective,
            limits=limits,
        )
        return _json(result, 200 if result.comparison is not None else 422)
    except (KeyError, ValidationError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=422)
