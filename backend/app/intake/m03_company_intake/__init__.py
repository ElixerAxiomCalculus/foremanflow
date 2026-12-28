from app.intake.m03_company_intake.completeness_scorer import CompletenessScorer
from app.intake.m03_company_intake.field_validator import FieldValidator
from app.intake.m03_company_intake.intake_interviewer import IntakeInterviewer
from app.intake.m03_company_intake.stage_brancher import StageBrancher
from app.intake.m03_company_intake.statement_importer import StatementImporter

AGENTS = [IntakeInterviewer, StatementImporter, FieldValidator, StageBrancher, CompletenessScorer]
