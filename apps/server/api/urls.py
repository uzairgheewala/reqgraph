from django.urls import path

from api import views

urlpatterns = [
    path("health", views.health),
    path("version", views.version),
    path("schemas", views.schemas),
    path("schemas/<str:name>", views.schema_detail),
    path("compiler/validate", views.validate_program),
    path("compiler/compile", views.compile_program_view),
    path("policies/resolve", views.resolve_policies_view),
    path("exceptions/apply", views.apply_exceptions_view),
    path("eligibility/build", views.eligibility_view),
    path("evaluate", views.evaluate_view),
    path("allocations/build", views.allocation_problem_view),
    path("solvers/run", views.solve_view),
    path("solvers/compare", views.compare_solvers_view),
    path("audits/run", views.run_audit_view),
    path("audits/replay", views.replay_audit_view),
    path("certificates/compare", views.compare_certificates_view),
    path("explanations/project", views.project_explanation_view),
]
