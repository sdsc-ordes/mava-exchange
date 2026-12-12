"""MAVA profile check that SHACL cannot express: toolDataModel is a JSON object."""
import json

from rocrate_validator.models import ValidationContext
from rocrate_validator.requirements.python import PyFunctionCheck, check, requirement


@requirement(name="MAVA tool data model")
class ToolDataModelChecker(PyFunctionCheck):
    """mava:toolDataModelMetadata MUST be a string holding a JSON object."""

    @check(name="toolDataModel is a JSON object")
    def check_tool_data_model(self, context: ValidationContext) -> bool:
        ok = True
        for action in context.ro_crate.metadata.get_entities_by_type("CreateAction"):
            value = action.get_property("toolDataModel")
            if value is None:
                continue
            try:
                parsed = json.loads(value) if isinstance(value, str) else None
            except ValueError:
                parsed = None
            if not isinstance(parsed, dict):
                context.result.add_issue(
                    "toolDataModel MUST be a string holding a JSON object", self,
                    violatingEntity=action.id, violatingProperty="toolDataModel",
                )
                ok = False
        return ok
