from app.acquisition.m07_fetch.api_connector_pool import ApiConnectorPool
from app.acquisition.m07_fetch.change_watcher import ChangeWatcher
from app.acquisition.m07_fetch.document_downloader import DocumentDownloader
from app.acquisition.m07_fetch.licensed_import_desk import LicensedImportDesk
from app.acquisition.m07_fetch.web_crawler import WebCrawler

AGENTS = [ApiConnectorPool, WebCrawler, DocumentDownloader, LicensedImportDesk, ChangeWatcher]
