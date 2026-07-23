from django.urls import path
from api import views

urlpatterns = [
    path("health", views.health),
    path("version", views.version),
    path("schemas", views.schemas),
    path("schemas/<str:name>", views.schema_detail),
    path("compiler/validate", views.validate_program),
    path("compiler/compile", views.compile_program_view),
    path("eligibility/build", views.eligibility_view),
    path("evaluate", views.evaluate_view),
]
