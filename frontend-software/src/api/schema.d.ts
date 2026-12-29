export interface paths {
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/agents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Agents */
        get: operations["agents_agents_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/companies/{company_id}/removal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete Company
         * @description Delete a company for good, with its runs, private files, saved states and the backups that hold it.
         */
        post: operations["delete_company_companies__company_id__removal_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/companies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Companies */
        get: operations["list_companies_companies_get"];
        put?: never;
        /** Save Company */
        post: operations["save_company_companies_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/companies/{company_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read Company */
        get: operations["read_company_companies__company_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/chat/intake": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Chat
         * @description One message in; the next question and proposed fields out.
         */
        post: operations["chat_chat_intake_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/intake/form": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Form
         * @description The company form as the frontend draws it.
         */
        get: operations["form_intake_form_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/peer-groups": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Groups
         * @description Every named set of peer files, with the companies that use it.
         */
        get: operations["list_groups_peer_groups_get"];
        put?: never;
        /**
         * Save Group
         * @description A new peer group, or the one that already has this name.
         */
        post: operations["save_group_peer_groups_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Imports
         * @description Files of all peer groups, or with a company_id those of its group and its private ones.
         */
        get: operations["list_imports_imports_get"];
        put?: never;
        /**
         * Upload
         * @description Store a report or export under a generated name.
         */
        post: operations["upload_imports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Runs */
        get: operations["list_runs_runs_get"];
        put?: never;
        /** Start */
        post: operations["start_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_runs__run_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** View */
        get: operations["view_runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}/approvals/{gate}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Approve */
        post: operations["approve_runs__run_id__approvals__gate__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Events */
        get: operations["events_runs__run_id__events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}/report": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Report
         * @description The finished report as data, a web page or a PDF.
         */
        get: operations["report_runs__run_id__report_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/runs/{run_id}/questions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Ask
         * @description Answer from stored, verified claims, or propose a new run.
         */
        post: operations["ask_runs__run_id__questions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/evidence/{record_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Evidence */
        get: operations["evidence_evidence__record_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Reviews */
        get: operations["reviews_reviews_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/reviews/{item_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Decide
         * @description Save a person's decision; a correction adds a new row beside the old one.
         */
        post: operations["decide_reviews__item_id__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/settings/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Sources
         * @description Whether each key is there, never the key.
         */
        get: operations["sources_settings_sources_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/settings/sources/{source}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Change Source
         * @description Save or remove the keys of one source, or note that the account is being checked.
         */
        post: operations["change_source_settings_sources__source__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/settings/sources/{source}/test": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Test Source
         * @description One small real request with the saved key.
         */
        post: operations["test_source_settings_sources__source__test_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AgentInfo */
        AgentInfo: {
            /** Id */
            id: string;
            /** Name */
            name: string;
            /** Module */
            module: string;
            /** Kind */
            kind: string;
            /** Method */
            method: string;
            /** Build Step */
            build_step: string;
            /** Status */
            status: string;
            /** Sub Agents */
            sub_agents: string[];
        };
        /** AgentList */
        AgentList: {
            /** Built */
            built: number;
            /** Total */
            total: number;
            /** Agents */
            agents: components["schemas"]["AgentInfo"][];
        };
        /** AnswerSentence */
        AnswerSentence: {
            /** Text */
            text: string;
            /** Claims */
            claims: string[];
        };
        /** AnswerView */
        AnswerView: {
            /** Run Id */
            run_id: string;
            /** Question */
            question: string;
            /** Sentences */
            sentences: components["schemas"]["AnswerSentence"][];
            /** Writer */
            writer: string | null;
            /** Needs New Run */
            needs_new_run: boolean;
            /** Proposal */
            proposal: {
                [key: string]: unknown;
            } | null;
            /** Message */
            message: string | null;
        };
        /** ApprovalRequest */
        ApprovalRequest: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "approve" | "edit" | "reject";
            /** Edits */
            edits?: {
                [key: string]: unknown;
            };
            /**
             * Actor
             * @default founder
             */
            actor: string;
            /**
             * Note
             * @default
             */
            note: string;
        };
        /** Body_upload_imports_post */
        Body_upload_imports_post: {
            /**
             * File
             * Format: binary
             */
            file: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "panel_template" | "prowess" | "capitaline" | "company_statement" | "product_lines" | "annual_report" | "investor_presentation" | "datasheet" | "news" | "papers" | "market_report" | "trade_data" | "price_series" | "company_page" | "golden_figures" | "golden_peers" | "peer_list";
            /** Firm */
            firm?: string | null;
            /** Company Id */
            company_id?: string | null;
            /** Group Id */
            group_id?: string | null;
            /** Period */
            period?: string | null;
            /** Publisher */
            publisher?: string | null;
            /** Published */
            published?: string | null;
            /** Source */
            source?: string | null;
            /**
             * Synthetic
             * @default false
             */
            synthetic: boolean;
        };
        /** ChatIn */
        ChatIn: {
            /** Message */
            message: string;
            /** Company Id */
            company_id?: string | null;
        };
        /** ChatOut */
        ChatOut: {
            /** Question */
            question: string;
            /** Next */
            next: {
                [key: string]: unknown;
            } | null;
            /** Proposed */
            proposed: {
                [key: string]: unknown;
            }[];
            /**
             * Mode
             * @enum {string}
             */
            mode: "chat" | "form";
        };
        /** CompanyIn */
        CompanyIn: {
            /** Company Id */
            company_id?: string | null;
            /** Name */
            name: string;
            /**
             * Stage
             * @default operating
             * @enum {string}
             */
            stage: "operating" | "new_line" | "plan_only";
            /** Products */
            products?: string[];
            /** Processes */
            processes?: string[];
            /** Markets */
            markets?: string[];
            /** Sites */
            sites?: string[];
            /** Attributes */
            attributes?: {
                [key: string]: string | number | boolean | null;
            };
            /** Figures */
            figures?: components["schemas"]["Figure-Input"][];
            /** Technology */
            technology?: {
                [key: string]: number | null;
            };
            /**
             * Synthetic
             * @default false
             */
            synthetic: boolean;
            /** Group Id */
            group_id?: string | null;
        };
        /** CompanyList */
        CompanyList: {
            /** Companies */
            companies: components["schemas"]["CompanySummary"][];
            /** Total */
            total: number;
        };
        /** CompanyProfile */
        CompanyProfile: {
            /** Id */
            id?: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at?: string;
            /** Company Id */
            company_id?: string | null;
            /** Run Id */
            run_id?: string | null;
            /** Supersedes */
            supersedes?: string | null;
            /**
             * Synthetic
             * @default false
             */
            synthetic: boolean;
            /** Group Id */
            group_id?: string | null;
            /** Name */
            name: string;
            /**
             * Stage
             * @default operating
             * @enum {string}
             */
            stage: "operating" | "new_line" | "plan_only";
            /** Products */
            products?: string[];
            /** Processes */
            processes?: string[];
            /** Markets */
            markets?: string[];
            /** Sites */
            sites?: string[];
            /** Attributes */
            attributes?: {
                [key: string]: string | number | boolean | null;
            };
            /** Figures */
            figures?: components["schemas"]["Figure-Output"][];
            /** Technology */
            technology?: {
                [key: string]: number | null;
            };
            /**
             * Version
             * @default 1
             */
            version: number;
        };
        /** CompanyRemoved */
        CompanyRemoved: {
            /** Company Id */
            company_id: string;
            /** Runs */
            runs: number;
            /** Files */
            files: number;
        };
        /** CompanySaved */
        CompanySaved: {
            /** Company Id */
            company_id: string;
            /** Group Id */
            group_id: string | null;
            /** Version */
            version: number;
            /** Warnings */
            warnings: {
                [key: string]: unknown;
            }[];
        };
        /** CompanySummary */
        CompanySummary: {
            /** Company Id */
            company_id: string;
            /** Name */
            name: string;
            /** Stage */
            stage: string;
            /** Version */
            version: number;
            /** Synthetic */
            synthetic: boolean;
            /**
             * Saved At
             * Format: date-time
             */
            saved_at: string;
        };
        /** EvidenceView */
        EvidenceView: {
            /** Record Id */
            record_id: string;
            /** Record Type */
            record_type: string;
            /** Source */
            source: string | null;
            /** Page */
            page: string | null;
            /** Quote */
            quote: string | null;
            /** Tier */
            tier: number | null;
            /** Synthetic */
            synthetic: boolean;
            /** Record */
            record: {
                [key: string]: unknown;
            };
        };
        /** Figure */
        "Figure-Input": {
            /** Field Id */
            field_id: string;
            /** Value */
            value: number | string;
            /** Unit */
            unit: string;
            /** Currency */
            currency?: string | null;
            /** Period */
            period: string;
            /**
             * Status
             * @default actual
             * @enum {string}
             */
            status: "actual" | "estimate" | "plan";
            /**
             * Audited
             * @default false
             */
            audited: boolean;
            /** Scenario */
            scenario?: ("low" | "expected" | "high") | null;
            /** Basis Note */
            basis_note?: ("contract" | "letter_of_intent" | "estimate" | "guess") | null;
        };
        /** Figure */
        "Figure-Output": {
            /** Field Id */
            field_id: string;
            /** Value */
            value: string;
            /** Unit */
            unit: string;
            /** Currency */
            currency?: string | null;
            /** Period */
            period: string;
            /**
             * Status
             * @default actual
             * @enum {string}
             */
            status: "actual" | "estimate" | "plan";
            /**
             * Audited
             * @default false
             */
            audited: boolean;
            /** Scenario */
            scenario?: ("low" | "expected" | "high") | null;
            /** Basis Note */
            basis_note?: ("contract" | "letter_of_intent" | "estimate" | "guess") | null;
        };
        /** FormField */
        FormField: {
            /** Id */
            id: string;
            /** Label */
            label: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "money" | "number" | "percent" | "text" | "choice" | "list" | "flag";
            /** Unit */
            unit: string | null;
            /** Options */
            options: string[];
            /** Signed */
            signed: boolean;
            /** Only */
            only?: "goods" | null;
        };
        /** FormGroup */
        FormGroup: {
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Fields */
            fields: components["schemas"]["FormField"][];
        };
        /** FormStage */
        FormStage: {
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Required */
            required: string[];
        };
        /** GroupIn */
        GroupIn: {
            /** Name */
            name: string;
            /**
             * Synthetic
             * @default false
             */
            synthetic: boolean;
        };
        /** GroupList */
        GroupList: {
            /** Groups */
            groups: components["schemas"]["GroupView"][];
        };
        /** GroupView */
        GroupView: {
            /** Group Id */
            group_id: string;
            /** Name */
            name: string;
            /** Synthetic */
            synthetic: boolean;
            /** Files */
            files: number;
            /** Companies */
            companies: string[];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Health */
        Health: {
            /** Status */
            status: string;
            /** Store */
            store: string;
            /** Index */
            index: string;
            /** Small Models */
            small_models: {
                [key: string]: string;
            };
            /** Qwen */
            qwen: string;
            /** Sources */
            sources: {
                [key: string]: string;
            };
        };
        /** ImportList */
        ImportList: {
            /** Imports */
            imports: components["schemas"]["ImportSummary"][];
            /** Total */
            total: number;
        };
        /** ImportSaved */
        ImportSaved: {
            /** Document Id */
            document_id: string;
            /** Sha256 */
            sha256: string;
            /** Kind */
            kind: string;
            /** Status */
            status: string;
            /** Records */
            records: number;
            /** Problems */
            problems: {
                [key: string]: unknown;
            }[];
            /** Group Id */
            group_id: string | null;
        };
        /** ImportSummary */
        ImportSummary: {
            /** Document Id */
            document_id: string;
            /** Kind */
            kind: string;
            /** Firm */
            firm: string | null;
            /** Status */
            status: string;
            /** Records */
            records: number;
            /** Problems */
            problems: {
                [key: string]: unknown;
            }[];
            /** Private */
            private: boolean;
            /** Synthetic */
            synthetic: boolean;
            /** Group Id */
            group_id: string | null;
            /**
             * Saved At
             * Format: date-time
             */
            saved_at: string;
        };
        /** IntakeForm */
        IntakeForm: {
            /** Stages */
            stages: components["schemas"]["FormStage"][];
            /** Groups */
            groups: components["schemas"]["FormGroup"][];
        };
        /** Question */
        Question: {
            /** Question */
            question: string;
        };
        /** Report */
        Report: {
            /** Run Id */
            run_id: string;
            /** Company Id */
            company_id: string;
            /**
             * Depth
             * @enum {string}
             */
            depth: "brief" | "full";
            /** Synthetic */
            synthetic: boolean;
            /** Snapshot Id */
            snapshot_id: string | null;
            /** Seed */
            seed: number;
            /** Blocks */
            blocks: {
                [key: string]: unknown;
            }[];
            answer?: components["schemas"]["AnswerView"] | null;
        };
        /** ReviewDecision */
        ReviewDecision: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "accept" | "correct" | "reject";
            /** Correction */
            correction?: {
                [key: string]: unknown;
            };
            /**
             * Actor
             * @default reviewer
             */
            actor: string;
        };
        /** ReviewItem */
        ReviewItem: {
            /** Id */
            id?: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at?: string;
            /** Company Id */
            company_id?: string | null;
            /** Run Id */
            run_id?: string | null;
            /** Supersedes */
            supersedes?: string | null;
            /**
             * Synthetic
             * @default false
             */
            synthetic: boolean;
            /** Group Id */
            group_id?: string | null;
            /** Kind */
            kind: string;
            /** Subject */
            subject: string;
            /** Question */
            question: string;
            /** Payload */
            payload?: {
                [key: string]: unknown;
            };
            /** Options */
            options?: string[];
            /** Raised By */
            raised_by: string;
            /**
             * Status
             * @default open
             * @enum {string}
             */
            status: "open" | "accepted" | "corrected" | "rejected";
            /** Decision */
            decision?: {
                [key: string]: unknown;
            };
        };
        /** ReviewList */
        ReviewList: {
            /** Open */
            open: number;
            /** Items */
            items: components["schemas"]["ReviewItem"][];
        };
        /** RunAccepted */
        RunAccepted: {
            /** Run Id */
            run_id: string;
            /** Status */
            status: string;
        };
        /** RunList */
        RunList: {
            /** Runs */
            runs: components["schemas"]["RunSummary"][];
            /** Total */
            total: number;
        };
        /** RunRequest */
        RunRequest: {
            /** Company Id */
            company_id: string;
            /** Goals */
            goals?: string[];
            /**
             * Depth
             * @default full
             * @enum {string}
             */
            depth: "brief" | "full";
            /**
             * Seed
             * @default 7
             */
            seed: number;
            /**
             * Offline
             * @default false
             */
            offline: boolean;
            /** Question */
            question?: string | null;
        };
        /** RunSummary */
        RunSummary: {
            /** Run Id */
            run_id: string;
            /** Company Id */
            company_id: string;
            /** Status */
            status: string;
            /** Step */
            step: number;
            /** Step Name */
            step_name: string;
            /** Pending Gate */
            pending_gate: string | null;
            /** Synthetic */
            synthetic: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** RunView */
        RunView: {
            /** Run Id */
            run_id: string;
            /** Company Id */
            company_id: string;
            /** Status */
            status: string;
            /** Step */
            step: number;
            /** Step Name */
            step_name: string;
            /** Pending Approval */
            pending_approval: {
                [key: string]: unknown;
            } | null;
            usage: components["schemas"]["Usage"];
            /** Message */
            message: string;
        };
        /** SourceIn */
        SourceIn: {
            /**
             * Action
             * @default save
             * @enum {string}
             */
            action: "save" | "remove" | "wait";
            /** Values */
            values?: {
                [key: string]: string;
            };
            /** Limit */
            limit?: number | null;
        };
        /** SourceLimit */
        SourceLimit: {
            /** Amount */
            amount: number;
            /** Free */
            free: number;
            /** Unit */
            unit: string;
            /** Period */
            period: string;
        };
        /** SourceList */
        SourceList: {
            /** Sources */
            sources: components["schemas"]["SourceState"][];
        };
        /** SourceState */
        SourceState: {
            /** Source */
            source: string;
            /** Name */
            name: string;
            /**
             * Status
             * @enum {string}
             */
            status: "set" | "not set" | "waiting";
            /** Fields */
            fields: string[];
            /** Waiting Since */
            waiting_since?: string | null;
            last_test?: components["schemas"]["SourceTest"] | null;
            limit?: components["schemas"]["SourceLimit"] | null;
        };
        /** SourceTest */
        SourceTest: {
            /**
             * Result
             * @enum {string}
             */
            result: "works" | "refused" | "busy" | "unreachable" | "not_set";
            /** Message */
            message: string;
            /** At */
            at: string;
        };
        /** Usage */
        Usage: {
            /**
             * Calls
             * @default 0
             */
            calls: number;
            /**
             * Tokens In
             * @default 0
             */
            tokens_in: number;
            /**
             * Tokens Out
             * @default 0
             */
            tokens_out: number;
            /**
             * Seconds
             * @default 0
             */
            seconds: number;
            /**
             * Retries
             * @default 0
             */
            retries: number;
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
            /** Input */
            input?: unknown;
            /** Context */
            ctx?: Record<string, never>;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    health_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Health"];
                };
            };
        };
    };
    agents_agents_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AgentList"];
                };
            };
        };
    };
    delete_company_companies__company_id__removal_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                company_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompanyRemoved"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_companies_companies_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompanyList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_company_companies_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CompanyIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompanySaved"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_company_companies__company_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                company_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompanyProfile"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    chat_chat_intake_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChatIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChatOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    form_intake_form_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeForm"];
                };
            };
        };
    };
    list_groups_peer_groups_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GroupList"];
                };
            };
        };
    };
    save_group_peer_groups_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GroupIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GroupView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_imports_imports_get: {
        parameters: {
            query?: {
                company_id?: string | null;
                kind?: ("panel_template" | "prowess" | "capitaline" | "company_statement" | "product_lines" | "annual_report" | "investor_presentation" | "datasheet" | "news" | "papers" | "market_report" | "trade_data" | "price_series" | "company_page" | "golden_figures" | "golden_peers" | "peer_list") | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_imports_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_imports_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportSaved"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_runs_runs_get: {
        parameters: {
            query?: {
                company_id?: string | null;
                status?: ("queued" | "running" | "waiting" | "resuming" | "finished" | "failed" | "rejected" | "cancelled") | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_runs_post: {
        parameters: {
            query?: never;
            header?: {
                "idempotency-key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunAccepted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_runs__run_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunAccepted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    view_runs__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    approve_runs__run_id__approvals__gate__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                gate: "C1" | "C2" | "C3";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ApprovalRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunAccepted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    events_runs__run_id__events_get: {
        parameters: {
            query?: never;
            header?: {
                "last-event-id"?: string | null;
            };
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    report_runs__run_id__report_get: {
        parameters: {
            query?: {
                depth?: "brief" | "full";
                format?: "json" | "html" | "pdf";
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Report"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ask_runs__run_id__questions_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Question"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AnswerView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    evidence_evidence__record_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                record_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EvidenceView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reviews_reviews_get: {
        parameters: {
            query?: {
                company_id?: string | null;
                status?: "open" | "all";
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    decide_reviews__item_id__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                item_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReviewDecision"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewItem"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    sources_settings_sources_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceList"];
                };
            };
        };
    };
    change_source_settings_sources__source__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SourceIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceState"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    test_source_settings_sources__source__test_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceState"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
