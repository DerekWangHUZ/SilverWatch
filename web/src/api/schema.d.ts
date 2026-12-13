// Generated from docs/contracts/openapi.yaml by npm run types:api.
export interface paths {
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Login */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Me */
        get: operations["me_api_v1_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Elders */
        get: operations["list_elders_api_v1_elders_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Elder Detail */
        get: operations["elder_detail_api_v1_elders__elder_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /**
         * Update Elder Profile
         * @description 更新老人健康与居家环境画像（仅 caregiver；强制隐私黑名单扫描）。
         */
        patch: operations["update_elder_profile_api_v1_elders__elder_id__profile_patch"];
        trace?: never;
    };
    "/api/v1/knowledge/{kb_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Knowledge Detail
         * @description 查询适老护理知识库单条循证指南全文。
         */
        get: operations["knowledge_detail_api_v1_knowledge__kb_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/devices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Devices */
        get: operations["list_devices_api_v1_devices_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/devices/{device_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Device Detail */
        get: operations["device_detail_api_v1_devices__device_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/telemetry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Elder Telemetry */
        get: operations["elder_telemetry_api_v1_elders__elder_id__telemetry_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/report": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Elder Weekly Report */
        get: operations["elder_weekly_report_api_v1_elders__elder_id__report_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Incidents */
        get: operations["list_incidents_api_v1_incidents_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Incident Detail */
        get: operations["incident_detail_api_v1_incidents__incident_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Incident Action
         * @description 照护员流转工单（仅 caregiver；支持 Idempotency-Key 幂等）。
         */
        post: operations["incident_action_api_v1_incidents__incident_id__actions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}/timeline": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Incident Timeline */
        get: operations["incident_timeline_api_v1_incidents__incident_id__timeline_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}/interpretation": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Interpretation */
        get: operations["get_interpretation_api_v1_incidents__incident_id__interpretation_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}/interpretation/regenerate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Regenerate Interpretation */
        post: operations["regenerate_interpretation_api_v1_incidents__incident_id__interpretation_regenerate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/incidents/{incident_id}/clip": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Incident Clip */
        get: operations["incident_clip_api_v1_incidents__incident_id__clip_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me/notifications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Notifications */
        get: operations["list_notifications_api_v1_me_notifications_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me/notifications/{notification_id}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Mark Read */
        post: operations["mark_read_api_v1_me_notifications__notification_id__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/demo/scenarios": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Scenarios */
        get: operations["list_scenarios_api_v1_demo_scenarios_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/demo/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Run */
        post: operations["create_run_api_v1_demo_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/demo/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Run Status */
        get: operations["run_status_api_v1_demo_runs__run_id__get"];
        put?: never;
        post?: never;
        /** Abort Run */
        delete: operations["abort_run_api_v1_demo_runs__run_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ingest/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Ingest Events
         * @description 批量上报事件（1..100 条）：accepted / duplicates / rejected 三段语义。
         */
        post: operations["ingest_events_api_v1_ingest_events_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ingest/telemetry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ingest Telemetry */
        post: operations["ingest_telemetry_api_v1_ingest_telemetry_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ingest/clips": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ingest Clips */
        post: operations["ingest_clips_api_v1_ingest_clips_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ingest/heartbeats": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ingest Heartbeats */
        post: operations["ingest_heartbeats_api_v1_ingest_heartbeats_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/risk": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Elder Risk */
        get: operations["get_elder_risk_api_v1_elders__elder_id__risk_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/risk/evaluate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Evaluate Elder Risk Endpoint */
        post: operations["evaluate_elder_risk_endpoint_api_v1_elders__elder_id__risk_evaluate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/risk-alerts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Risk Alerts */
        get: operations["list_risk_alerts_api_v1_risk_alerts_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/risk-alerts/{alert_id}/ack": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ack Risk Alert */
        post: operations["ack_risk_alert_api_v1_risk_alerts__alert_id__ack_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/demo/precursor-seed": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Seed Demo Precursor
         * @description 非生产环境下，为演示老人注入 7 日基线 + 近 24h 前兆异常并触发评估。
         */
        post: operations["seed_demo_precursor_api_v1_demo_precursor_seed_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/copilot/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Copilot History */
        get: operations["copilot_history_api_v1_elders__elder_id__copilot_history_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/copilot/chat": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Copilot Chat */
        post: operations["copilot_chat_api_v1_elders__elder_id__copilot_chat_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/elders/{elder_id}/copilot/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Copilot Draft */
        post: operations["copilot_draft_api_v1_elders__elder_id__copilot_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ws/ticket": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Ws Ticket */
        post: operations["create_ws_ticket_api_v1_ws_ticket_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/healthz": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Healthz */
        get: operations["healthz_healthz_get"];
        put?: never;
        post?: never;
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
        /** ActionRecordOut */
        ActionRecordOut: {
            /** Action Id */
            action_id: string;
            /** Action */
            action: string;
            /** Actor Name */
            actor_name: string;
            /** Note */
            note: string;
            /** Created At */
            created_at: string;
        };
        /** ActionRequest */
        ActionRequest: {
            /**
             * Action
             * @enum {string}
             */
            action: "ack" | "dispatch" | "resolve" | "mark_false_alarm";
            /**
             * Note
             * @default
             */
            note: string;
        };
        /** ActionResponse */
        ActionResponse: {
            /** Incident Id */
            incident_id: string;
            /** Care Status */
            care_status: string;
            /** Edge Status */
            edge_status: string;
            action_record: components["schemas"]["ActionRecordOut"];
        };
        /** CopilotChatRequest */
        CopilotChatRequest: {
            /** Question */
            question: string;
            /** Incident Id */
            incident_id?: string | null;
        };
        /** CopilotChatResponse */
        CopilotChatResponse: {
            /** Message Id */
            message_id: string;
            /** Elder Id */
            elder_id: string;
            /** Incident Id */
            incident_id?: string | null;
            /** Answer */
            answer: string;
            /** Evidence Points */
            evidence_points?: string[];
            /** Knowledge Citations */
            knowledge_citations?: components["schemas"]["KnowledgeCitation"][];
            /** Suggested Followups */
            suggested_followups?: string[];
            /** Model Meta */
            model_meta?: {
                [key: string]: unknown;
            };
            /** Created At */
            created_at: string;
        };
        /** CopilotDraftRequest */
        CopilotDraftRequest: {
            /**
             * Draft Type
             * @enum {string}
             */
            draft_type: "callback_script" | "care_note" | "shift_handover" | "family_checklist";
            /** Incident Id */
            incident_id?: string | null;
        };
        /** CopilotDraftResponse */
        CopilotDraftResponse: {
            /** Draft Type */
            draft_type: string;
            /** Title */
            title: string;
            /** Content */
            content: string;
            /** Checklist */
            checklist?: string[];
            /** Knowledge Citations */
            knowledge_citations?: components["schemas"]["KnowledgeCitation"][];
            /** Model Meta */
            model_meta?: {
                [key: string]: unknown;
            };
        };
        /** CopilotHistoryItem */
        CopilotHistoryItem: {
            /** Message Id */
            message_id: string;
            /**
             * Role
             * @enum {string}
             */
            role: "user" | "assistant";
            /** Content */
            content: string;
            /** Evidence Points */
            evidence_points?: string[];
            /** Knowledge Citations */
            knowledge_citations?: components["schemas"]["KnowledgeCitation"][];
            /** Suggested Followups */
            suggested_followups?: string[];
            /** Model Meta */
            model_meta?: {
                [key: string]: unknown;
            };
            /** Created At */
            created_at: string;
        };
        /** CopilotHistoryResponse */
        CopilotHistoryResponse: {
            /** Elder Id */
            elder_id: string;
            /** Incident Id */
            incident_id?: string | null;
            /** Items */
            items: components["schemas"]["CopilotHistoryItem"][];
        };
        /** DemoRunOut */
        DemoRunOut: {
            /** Run Id */
            run_id: string;
            /** Status */
            status: string;
            /** Device Id */
            device_id: string;
            /**
             * Outbox Pending
             * @default 0
             */
            outbox_pending: number;
        };
        /** DemoRunRequest */
        DemoRunRequest: {
            /** Scenario Id */
            scenario_id: string;
            /**
             * Elder Id
             * @default eld_demo_01
             */
            elder_id: string;
            /**
             * Speed
             * @default 1
             */
            speed: number;
            /**
             * Simulate Outage
             * @default false
             */
            simulate_outage: boolean;
        };
        /** DemoScenarioListResponse */
        DemoScenarioListResponse: {
            /** Items */
            items: components["schemas"]["DemoScenarioOut"][];
        };
        /** DemoScenarioOut */
        DemoScenarioOut: {
            /** Scenario Id */
            scenario_id: string;
            /** Title */
            title: string;
            /** Duration S */
            duration_s: number;
            /** Description */
            description: string;
        };
        /** DeviceDetailOut */
        DeviceDetailOut: {
            /** Device Id */
            device_id: string;
            /** Elder Id */
            elder_id?: string | null;
            /**
             * Online
             * @default false
             */
            online: boolean;
            /**
             * Wearable Link
             * @default true
             */
            wearable_link: boolean;
            /**
             * Oled Ok
             * @default true
             */
            oled_ok: boolean;
            /**
             * Sd Ok
             * @default true
             */
            sd_ok: boolean;
            /**
             * Csi Mode
             * @default stub
             */
            csi_mode: string;
            /**
             * Fw Version
             * @default
             */
            fw_version: string;
            /**
             * Current Edge State
             * @default idle
             */
            current_edge_state: string;
            /** Frames Ok */
            frames_ok?: number | null;
            /** Frames Bad */
            frames_bad?: number | null;
            /**
             * Last Boot Id
             * @default 0
             */
            last_boot_id: number;
            /**
             * Last Evt Seq
             * @default 0
             */
            last_evt_seq: number;
            /** Last Heartbeat At */
            last_heartbeat_at?: string | null;
        };
        /** DeviceListResponse */
        DeviceListResponse: {
            /** Items */
            items: components["schemas"]["DeviceOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
        };
        /** DeviceOut */
        DeviceOut: {
            /** Device Id */
            device_id: string;
            /** Elder Id */
            elder_id?: string | null;
            /**
             * Online
             * @default false
             */
            online: boolean;
            /**
             * Wearable Link
             * @default true
             */
            wearable_link: boolean;
            /**
             * Oled Ok
             * @default true
             */
            oled_ok: boolean;
            /**
             * Sd Ok
             * @default true
             */
            sd_ok: boolean;
            /**
             * Csi Mode
             * @default stub
             */
            csi_mode: string;
            /**
             * Fw Version
             * @default
             */
            fw_version: string;
            /**
             * Current Edge State
             * @default idle
             */
            current_edge_state: string;
            /** Frames Ok */
            frames_ok?: number | null;
            /** Frames Bad */
            frames_bad?: number | null;
        };
        /** ElderCard */
        ElderCard: {
            /** Elder Id */
            elder_id: string;
            /** Display Name */
            display_name: string;
            /** Age */
            age?: number | null;
            /** Living Mode */
            living_mode: string;
            /** Device Id */
            device_id?: string | null;
            /**
             * Device Online
             * @default false
             */
            device_online: boolean;
            /**
             * Wearable Link
             * @default true
             */
            wearable_link: boolean;
            /**
             * Current Edge State
             * @default idle
             */
            current_edge_state: string;
            /** Last Acc Peak G */
            last_acc_peak_g?: number | null;
            /** Active Incident Id */
            active_incident_id?: string | null;
            /** Last Seen At */
            last_seen_at?: string | null;
            health_profile?: components["schemas"]["ElderHealthProfile"];
        };
        /** ElderHealthProfile */
        ElderHealthProfile: {
            /** Chronic Conditions */
            chronic_conditions?: string[];
            /**
             * Mobility Aid
             * @default 无
             */
            mobility_aid: string;
            /**
             * Fall History 90D
             * @default 0
             */
            fall_history_90d: number;
            /** Home Hazards */
            home_hazards?: string[];
            /**
             * Care Notes
             * @default
             */
            care_notes: string;
            /**
             * Emergency Contact Hint
             * @default
             */
            emergency_contact_hint: string;
        };
        /** ElderListResponse */
        ElderListResponse: {
            /** Items */
            items: components["schemas"]["ElderCard"][];
            /** Next Cursor */
            next_cursor?: string | null;
        };
        /** EventsIngestResult */
        EventsIngestResult: {
            /** Accepted */
            accepted: string[];
            /** Duplicates */
            duplicates: string[];
            /** Rejected */
            rejected: components["schemas"]["RejectedItem"][];
            /** Server Time */
            server_time: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** IncidentListResponse */
        IncidentListResponse: {
            /** Items */
            items: components["schemas"]["IncidentOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
        };
        /** IncidentOut */
        IncidentOut: {
            /** Incident Id */
            incident_id: string;
            /** Elder Id */
            elder_id: string;
            /** Device Id */
            device_id: string;
            /** Event Id */
            event_id: string;
            /** Source */
            source: string;
            /** Care Status */
            care_status: string;
            /** Edge Status */
            edge_status: string;
            /** Peak Acc G */
            peak_acc_g: number;
            /** Confirm Latency Ms */
            confirm_latency_ms: number;
            /** Impact At */
            impact_at: string;
            /** Confirmed At */
            confirmed_at: string;
            /** Has Clip */
            has_clip: boolean;
            /** Created At */
            created_at: string;
            /** Updated At */
            updated_at: string;
            interpretation?: components["schemas"]["InterpretationSummary"] | null;
        };
        /** InterpretationOut */
        InterpretationOut: {
            /** Status */
            status: string;
            /** Severity */
            severity: string;
            /** Headline */
            headline: string;
            /** Narrative */
            narrative: string;
            /**
             * Risk Factors
             * @default []
             */
            risk_factors: string[];
            /**
             * Recommended Actions
             * @default []
             */
            recommended_actions: components["schemas"]["RecommendedAction"][];
            /** Caregiver Brief */
            caregiver_brief: string;
            /** Family Notice */
            family_notice: string;
            /**
             * Model Meta
             * @default {}
             */
            model_meta: {
                [key: string]: unknown;
            };
            motion_semantics?: components["schemas"]["MotionSemanticsOut"] | null;
            /**
             * Knowledge Citations
             * @default []
             */
            knowledge_citations: components["schemas"]["KnowledgeCitation"][];
            /**
             * Reasoning Steps
             * @default []
             */
            reasoning_steps: string[];
        };
        /** InterpretationSummary */
        InterpretationSummary: {
            /** Status */
            status: string;
            /** Severity */
            severity: string;
            /** Headline */
            headline: string;
            /**
             * Is Fallback
             * @default false
             */
            is_fallback: boolean;
        };
        /** KnowledgeCardOut */
        KnowledgeCardOut: {
            /** Kb Id */
            kb_id: string;
            /** Title */
            title: string;
            /** Category */
            category: string;
            /** Source */
            source: string;
            /** Tags */
            tags?: string[];
            /** Summary */
            summary: string;
        };
        /** KnowledgeCitation */
        KnowledgeCitation: {
            /** Kb Id */
            kb_id: string;
            /** Title */
            title: string;
            /** Category */
            category: string;
            /** Source */
            source: string;
        };
        /** LoginRequest */
        LoginRequest: {
            /** Username */
            username: string;
            /** Password */
            password: string;
        };
        /** MotionPhase */
        MotionPhase: {
            /** Phase Id */
            phase_id: string;
            /** Label */
            label: string;
            /** Start Ms */
            start_ms: number;
            /** End Ms */
            end_ms: number;
            /** Anchor Ms */
            anchor_ms: number;
            /** Summary */
            summary: string;
        };
        /** MotionSemanticsOut */
        MotionSemanticsOut: {
            /**
             * Available
             * @default false
             */
            available: boolean;
            /**
             * Rate Hz
             * @default 50
             */
            rate_hz: number;
            /**
             * Sample Count
             * @default 0
             */
            sample_count: number;
            /**
             * Pre Activity
             * @default unknown
             */
            pre_activity: string;
            /**
             * Pre Walk Ratio
             * @default 0
             */
            pre_walk_ratio: number;
            /**
             * Pre Avg Gyro Dps
             * @default 0
             */
            pre_avg_gyro_dps: number;
            /**
             * Primary Peak G
             * @default 0
             */
            primary_peak_g: number;
            /**
             * Peak Gyro Dps
             * @default 0
             */
            peak_gyro_dps: number;
            /**
             * Impulse Duration Ms
             * @default 0
             */
            impulse_duration_ms: number;
            /**
             * Secondary Impact Detected
             * @default false
             */
            secondary_impact_detected: boolean;
            /** Secondary Impact G */
            secondary_impact_g?: number | null;
            /** Secondary Impact Ms */
            secondary_impact_ms?: number | null;
            /** Posture Change Deg */
            posture_change_deg?: number | null;
            /**
             * Posture Shift Label
             * @default unknown
             */
            posture_shift_label: string;
            /**
             * Confirm Twitch Count
             * @default 0
             */
            confirm_twitch_count: number;
            /**
             * Struggle Attempt Count
             * @default 0
             */
            struggle_attempt_count: number;
            /**
             * Post Confirm Recovery
             * @default false
             */
            post_confirm_recovery: boolean;
            /** Final Posture Delta Deg */
            final_posture_delta_deg?: number | null;
            /** Phases */
            phases?: components["schemas"]["MotionPhase"][];
        };
        /** NotificationListResponse */
        NotificationListResponse: {
            /** Items */
            items: components["schemas"]["NotificationOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
        };
        /** NotificationOut */
        NotificationOut: {
            /** Notification Id */
            notification_id: string;
            /** Incident Id */
            incident_id: string;
            /** Headline */
            headline: string;
            /** Family Notice */
            family_notice: string;
            /** Read At */
            read_at?: string | null;
            /** Created At */
            created_at: string;
        };
        /** PrecursorSeedResponse */
        PrecursorSeedResponse: {
            /** Elder Id */
            elder_id: string;
            /** Device Id */
            device_id: string;
            /** Telemetry Points Added */
            telemetry_points_added: number;
            /** Near Miss Events Added */
            near_miss_events_added: number;
            alert: components["schemas"]["ProactiveAlertOut"];
        };
        /** ProactiveAlertOut */
        ProactiveAlertOut: {
            /** Alert Id */
            alert_id: string;
            /** Elder Id */
            elder_id: string;
            /** Risk Score */
            risk_score: number;
            /**
             * Risk Level
             * @enum {string}
             */
            risk_level: "low" | "elevated" | "high";
            /**
             * Status
             * @enum {string}
             */
            status: "active" | "acknowledged" | "dismissed";
            /**
             * Window Mode
             * @default rolling_7d
             */
            window_mode: string;
            /** Signals */
            signals?: components["schemas"]["ProactiveSignal"][];
            /** Summary */
            summary: string;
            /** Recommendations */
            recommendations?: string[];
            /**
             * Family Tip
             * @default
             */
            family_tip: string;
            /** Knowledge Citations */
            knowledge_citations?: components["schemas"]["KnowledgeCitation"][];
            /** Metrics */
            metrics?: {
                [key: string]: unknown;
            };
            /** Model Meta */
            model_meta?: {
                [key: string]: unknown;
            };
            /**
             * Ack By
             * @default
             */
            ack_by: string;
            /**
             * Ack Note
             * @default
             */
            ack_note: string;
            /** Ack At */
            ack_at?: string | null;
            /** Created At */
            created_at: string;
        };
        /** ProactiveSignal */
        ProactiveSignal: {
            /** Code */
            code: string;
            /** Label */
            label: string;
            /**
             * Severity
             * @enum {string}
             */
            severity: "low" | "medium" | "high";
            /** Baseline Value */
            baseline_value: string;
            /** Recent Value */
            recent_value: string;
            /** Delta Label */
            delta_label: string;
            /** Detail */
            detail: string;
        };
        /** RecommendedAction */
        RecommendedAction: {
            /** Priority */
            priority: number;
            /** Action */
            action: string;
            /** Detail */
            detail: string;
        };
        /** RegenerateResponse */
        RegenerateResponse: {
            /** Incident Id */
            incident_id: string;
            /**
             * Status
             * @default regenerate_queued
             */
            status: string;
        };
        /** RejectedItem */
        RejectedItem: {
            /** Event Id */
            event_id: string;
            /** Code */
            code: string;
            /** Reason */
            reason: string;
        };
        /** RiskAckRequest */
        RiskAckRequest: {
            /**
             * Action
             * @default acknowledge
             * @enum {string}
             */
            action: "acknowledge" | "dismiss";
            /**
             * Note
             * @default
             */
            note: string;
        };
        /** RiskAlertListResponse */
        RiskAlertListResponse: {
            /** Items */
            items: components["schemas"]["ProactiveAlertOut"][];
        };
        /** TelemetryPointOut */
        TelemetryPointOut: {
            /** Ts */
            ts: string;
            /** Acc G */
            acc_g: number[];
            /** Acc Peak G */
            acc_peak_g: number;
            /** Gyro Peak Dps */
            gyro_peak_dps: number;
            /** Csi Var */
            csi_var: number;
            /** State */
            state: number;
        };
        /** TelemetryResponse */
        TelemetryResponse: {
            /** Items */
            items: components["schemas"]["TelemetryPointOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
        };
        /** TimelineEntry */
        TimelineEntry: {
            /** Ts */
            ts: string;
            /**
             * Actor Type
             * @enum {string}
             */
            actor_type: "edge" | "cloud" | "ai" | "human";
            /** Event */
            event: string;
            /** Summary */
            summary: string;
        };
        /** TimelineMetrics */
        TimelineMetrics: {
            /** Edge Confirm Latency Ms */
            edge_confirm_latency_ms?: number | null;
            /** Edge To Cloud Ingest Ms */
            edge_to_cloud_ingest_ms?: number | null;
            /** Ingest To Ai Ready Ms */
            ingest_to_ai_ready_ms?: number | null;
            /** Confirm To Family Notified Ms */
            confirm_to_family_notified_ms?: number | null;
        };
        /** TimelineResponse */
        TimelineResponse: {
            /** Incident Id */
            incident_id: string;
            metrics: components["schemas"]["TimelineMetrics"];
            /** Entries */
            entries: components["schemas"]["TimelineEntry"][];
        };
        /** TokenResponse */
        TokenResponse: {
            /** Access Token */
            access_token: string;
            /**
             * Token Type
             * @default bearer
             */
            token_type: string;
            /** Expires In */
            expires_in: number;
            user: components["schemas"]["UserOut"];
        };
        /** UserOut */
        UserOut: {
            /** User Id */
            user_id: string;
            /** Role */
            role: string;
            /** Display Name */
            display_name: string;
            /**
             * Bound Elder Ids
             * @default []
             */
            bound_elder_ids: string[];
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
        /** WeeklyReportContent */
        WeeklyReportContent: {
            /** Summary */
            summary: string;
            /**
             * Risk Level
             * @enum {string}
             */
            risk_level: "low" | "medium" | "high" | "critical";
            /** Fall Count */
            fall_count: number;
            /** Near Miss Count */
            near_miss_count: number;
            /**
             * Activity Trend
             * @enum {string}
             */
            activity_trend: "up" | "down" | "stable";
            /** Recommendations */
            recommendations: string[];
            /** Family Summary */
            family_summary: string;
            /**
             * Model Meta
             * @default {}
             */
            model_meta: {
                [key: string]: unknown;
            };
            /**
             * Precursor Findings
             * @default []
             */
            precursor_findings: string[];
            /**
             * Knowledge Citations
             * @default []
             */
            knowledge_citations: components["schemas"]["KnowledgeCitation"][];
            /** Proactive Risk Score */
            proactive_risk_score?: number | null;
        };
        /** WeeklyReportOut */
        WeeklyReportOut: {
            /** Report Id */
            report_id: string;
            /** Elder Id */
            elder_id: string;
            /** Period Key */
            period_key: string;
            /** Period Start */
            period_start: string;
            /** Period End */
            period_end: string;
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "ready" | "fallback";
            content: components["schemas"]["WeeklyReportContent"];
            /** Created At */
            created_at: string;
        };
        /**
         * WsTicketResponse
         * @description WS 连接一次性票据：浏览器握手以 ?ticket= 携带，用后即焚。
         */
        WsTicketResponse: {
            /** Ticket */
            ticket: string;
            /** Expires In */
            expires_in: number;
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
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenResponse"];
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
    me_api_v1_me_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["UserOut"];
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
    list_elders_api_v1_elders_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["ElderListResponse"];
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
    elder_detail_api_v1_elders__elder_id__get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["ElderCard"];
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
    update_elder_profile_api_v1_elders__elder_id__profile_patch: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ElderHealthProfile"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ElderHealthProfile"];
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
    knowledge_detail_api_v1_knowledge__kb_id__get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                kb_id: string;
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
                    "application/json": components["schemas"]["KnowledgeCardOut"];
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
    list_devices_api_v1_devices_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["DeviceListResponse"];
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
    device_detail_api_v1_devices__device_id__get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                device_id: string;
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
                    "application/json": components["schemas"]["DeviceDetailOut"];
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
    elder_telemetry_api_v1_elders__elder_id__telemetry_get: {
        parameters: {
            query?: {
                from?: string;
                to?: string;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["TelemetryResponse"];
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
    elder_weekly_report_api_v1_elders__elder_id__report_get: {
        parameters: {
            query?: {
                period?: "last_7d";
                refresh?: boolean;
            };
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["WeeklyReportOut"];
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
    list_incidents_api_v1_incidents_get: {
        parameters: {
            query?: {
                care_status?: string | null;
                elder_id?: string | null;
                source?: string | null;
                cursor?: number;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["IncidentListResponse"];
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
    incident_detail_api_v1_incidents__incident_id__get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                incident_id: string;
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
                    "application/json": components["schemas"]["IncidentOut"];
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
    incident_action_api_v1_incidents__incident_id__actions_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
                authorization?: string | null;
            };
            path: {
                incident_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ActionRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActionResponse"];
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
    incident_timeline_api_v1_incidents__incident_id__timeline_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                incident_id: string;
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
                    "application/json": components["schemas"]["TimelineResponse"];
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
    get_interpretation_api_v1_incidents__incident_id__interpretation_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                incident_id: string;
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
                    "application/json": components["schemas"]["InterpretationOut"];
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
    regenerate_interpretation_api_v1_incidents__incident_id__interpretation_regenerate_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                incident_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RegenerateResponse"];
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
    incident_clip_api_v1_incidents__incident_id__clip_get: {
        parameters: {
            query?: {
                format?: string;
            };
            header?: {
                authorization?: string | null;
            };
            path: {
                incident_id: string;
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
    list_notifications_api_v1_me_notifications_get: {
        parameters: {
            query?: {
                unread_only?: boolean;
                cursor?: number;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["NotificationListResponse"];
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
    mark_read_api_v1_me_notifications__notification_id__read_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                notification_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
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
    list_scenarios_api_v1_demo_scenarios_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["DemoScenarioListResponse"];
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
    create_run_api_v1_demo_runs_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DemoRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DemoRunOut"];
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
    run_status_api_v1_demo_runs__run_id__get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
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
                    "application/json": components["schemas"]["DemoRunOut"];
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
    abort_run_api_v1_demo_runs__run_id__delete: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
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
    ingest_events_api_v1_ingest_events_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["EventsIngestResult"];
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
    ingest_telemetry_api_v1_ingest_telemetry_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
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
    ingest_clips_api_v1_ingest_clips_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            201: {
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
    ingest_heartbeats_api_v1_ingest_heartbeats_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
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
    get_elder_risk_api_v1_elders__elder_id__risk_get: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["ProactiveAlertOut"];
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
    evaluate_elder_risk_endpoint_api_v1_elders__elder_id__risk_evaluate_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["ProactiveAlertOut"];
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
    list_risk_alerts_api_v1_risk_alerts_get: {
        parameters: {
            query?: {
                status?: string | null;
                elder_id?: string | null;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["RiskAlertListResponse"];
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
    ack_risk_alert_api_v1_risk_alerts__alert_id__ack_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                alert_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RiskAckRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProactiveAlertOut"];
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
    seed_demo_precursor_api_v1_demo_precursor_seed_post: {
        parameters: {
            query?: {
                elder_id?: string;
            };
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["PrecursorSeedResponse"];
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
    copilot_history_api_v1_elders__elder_id__copilot_history_get: {
        parameters: {
            query?: {
                incident_id?: string | null;
                limit?: number;
            };
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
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
                    "application/json": components["schemas"]["CopilotHistoryResponse"];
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
    copilot_chat_api_v1_elders__elder_id__copilot_chat_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CopilotChatRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CopilotChatResponse"];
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
    copilot_draft_api_v1_elders__elder_id__copilot_draft_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
            path: {
                elder_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CopilotDraftRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CopilotDraftResponse"];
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
    create_ws_ticket_api_v1_ws_ticket_post: {
        parameters: {
            query?: never;
            header?: {
                authorization?: string | null;
            };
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
                    "application/json": components["schemas"]["WsTicketResponse"];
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
    healthz_healthz_get: {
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
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
}
