from app.intake.m05_peer_discovery.candidate_finder import CandidateFinder
from app.intake.m05_peer_discovery.evidence_verifier import EvidenceVerifier
from app.intake.m05_peer_discovery.peer_set_auditor import PeerSetAuditor
from app.intake.m05_peer_discovery.role_labeller import RoleLabeller
from app.intake.m05_peer_discovery.similarity_ranker import SimilarityRanker

AGENTS = [CandidateFinder, SimilarityRanker, EvidenceVerifier, RoleLabeller, PeerSetAuditor]
