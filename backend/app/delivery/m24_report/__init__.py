from app.delivery.m24_report.block_assembler import BlockAssembler
from app.delivery.m24_report.brief_writer import BriefWriter
from app.delivery.m24_report.exporter import Exporter
from app.delivery.m24_report.follow_up_answerer import FollowUpAnswerer
from app.delivery.m24_report.storyline_planner import StorylinePlanner

AGENTS = [StorylinePlanner, BlockAssembler, BriefWriter, Exporter, FollowUpAnswerer]
