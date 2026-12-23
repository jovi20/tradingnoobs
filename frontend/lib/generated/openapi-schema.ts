// Generated from backend/openapi/journal-baseline.openapi.json. Do not edit.
// Regenerate with: npm run generate:openapi-types

export interface OpenAPISchemas {
    AdminBackupResponse: {
        backup_id: string
        created_at: string
        database_backend: string
        message: string
        path: string
        status: OpenAPISchemas['AdminOperationStatus']
    }
    AdminBackupSummaryResponse: {
        backup_id: string
        created_at: string
        database_backend: string
        path: string
        size_bytes: number
    }
    AdminOperationStatus: 'SUCCESS' | 'FAILED'
    AdminOpsSummaryResponse: {
        active_business_lock_count: number
        active_integration_count: number
        active_user_count: number
        admin_count: number
        backup_count: number
        backup_provider_configured: boolean
        configured_integration_count: number
        database_backend: string
        enabled_feature_flag_count: number
        expired_business_lock_count: number
        expired_feature_flag_count: number
        job_counts: Record<string, number>
        latest_backup_at?: string | null
        platform_setting_count: number
        stale_running_job_count: number
        user_count: number
    }
    AdminPasswordResetResponse: {
        active_sessions_revoked: boolean
        message: string
        revoked_session_count: number
        revoked_token_count: number
        status: OpenAPISchemas['AdminOperationStatus']
        temporary_password: string
        user_public_id: string
    }
    AdminUserActiveUpdate: {
        is_active: boolean
    }
    AdminUserOperationResponse: {
        message: string
        role: string
        status: OpenAPISchemas['AdminOperationStatus']
        user_public_id: string
    }
    AdminUserRoleUpdate: {
        role: string
    }
    AdminUserSummaryResponse: {
        created_at: string
        email: string
        is_active: boolean
        last_login_at?: string | null
        public_id: string
        role: string
        status: string
    }
    AmbiguousOpenPositionDetail: {
        code: 'AMBIGUOUS_OPEN_POSITION'
        message: string
    }
    ArchiveOverdue: {
        week_start: string
    }
    ArchiveOverdueOut: {
        archived_count: number
        archived_impulse_public_ids: Array<string>
        week_start: string
    }
    AssetCoreTypeEnum: 'STOCK' | 'BOND' | 'FUND' | 'COMMODITY' | 'FX' | 'DERIVATIVE' | 'CRYPTO'
    AssetCurrencyEnum: 'USD' | 'HKD' | 'CNY' | 'EUR' | 'GBP'
    AssetMarketEnum: 'US' | 'HK' | 'A_SHARE' | 'CN_OTC' | 'FOREX' | 'COMMODITY_FUT' | 'UK' | 'CRYPTO'
    AssetMetadataResponse: {
        core_type: OpenAPISchemas['AssetCoreTypeEnum'] | null
        currency: OpenAPISchemas['AssetCurrencyEnum'] | null
        instrument: string | null
        market: OpenAPISchemas['AssetMarketEnum'] | null
        name: string | null
        sector: string | null
        symbol: string
    }
    Backfill: {
        occurred_at: string
        reason: string
    }
    BatchTypeEnum: 'ENTRY' | 'EXIT'
    Body_login_api_auth_login_post: {
        client_id?: string | null
        client_secret?: string | null
        grant_type?: string | null
        password: string
        scope?: string
        username: string
    }
    Body_upload_generic_import_api_positions_import_upload_post: {
        account_id: string
        adapter_kind?: string
        file: string
    }
    Body_upload_ibkr_flex_import_api_positions_import_ibkr_flex_upload_post: {
        account_id: string
        file: string
        source_timezone: string
    }
    CashDividendEffectEnum: 'RECEIVED' | 'PAID_IN_LIEU'
    ContextRailQuickFilter: {
        active: boolean
        key: string
        label: string
    }
    CrossReviewEvidenceRef: {
        kind: 'position' | 'research_link' | 'execution_check' | 'research_brief'
        label: string
        ref_id: string
    }
    CrossReviewPreviewRequest: {
        check_public_id?: string | null
        position_public_id?: string | null
    }
    CrossReviewPreviewResponse: {
        evidence_refs: Array<OpenAPISchemas['CrossReviewEvidenceRef']>
        excluded_fields: Array<string>
        included_fields: Array<string>
        prompt_text: string
    }
    DailySummaryCreate: {
        date: string
        market_mood?: string | null
        personal_mood?: string | null
        summary?: string | null
    }
    DailySummaryResponse: {
        created_at: string
        date: string
        id: number
        market_mood: string | null
        personal_mood: string | null
        summary: string | null
        user_id: number
    }
    DailySummaryUpdate: {
        market_mood?: string | null
        personal_mood?: string | null
        summary?: string | null
    }
    DashboardAccountBalance: {
        accounting_health: string
        broker: string
        journal_balance: number
        journal_balance_trusted: boolean
        name: string
    }
    DashboardStats: {
        account_balances?: Array<OpenAPISchemas['DashboardAccountBalance']>
        accounting_degraded?: boolean
        accounting_warnings?: Array<string>
        avg_pnl_ratio: number
        closed_trades: number
        journal_balance: number
        open_positions: number
        realized_pnl: number
        total_trades: number
        win_rate: number
    }
    DataSourceEnum: 'MANUAL' | 'IMPORTED' | 'SYNCED' | 'DERIVED' | 'AI_GENERATED'
    DecisionExport: {
        counts: OpenAPISchemas['DecisionExportCounts']
        exported_at: string
        format: 'decision-journal.v1'
        improvements: Array<OpenAPISchemas['ImprovementOut']>
        impulses: Array<OpenAPISchemas['DecisionImpulseExportOut']>
        manual_prices: Array<OpenAPISchemas['ManualPriceOut']>
        price_evaluations: Array<OpenAPISchemas['PriceEvaluationOut']>
        sha256: string
        timezone: string
        weekly_checks: Array<OpenAPISchemas['WeeklyCheckDetail']>
    }
    DecisionExportCounts: {
        improvement_versions: number
        improvements: number
        impulse_versions: number
        impulses: number
        manual_prices: number
        price_evaluations: number
        trade_links: number
        weekly_check_versions: number
        weekly_checks: number
    }
    DecisionImpulseExportOut: {
        backfill_reason: string
        contrarian_answer: 'WOULD_BUY' | 'WOULD_NOT_BUY' | 'UNSURE'
        entry_mode: 'LIVE' | 'BACKFILL'
        occurred_at: string
        public_id: string
        recorded_at: string
        versions: Array<OpenAPISchemas['ImpulseVersionOut']>
    }
    ExecutionDriftSummary: {
        entry_drift_pct?: number | null
        execution_quality?: string | null
        has_drift: boolean
    }
    FeatureFlagResponse: {
        actor_targets?: Array<string>
        created_at?: string | null
        description?: string | null
        enabled: boolean
        expires_at?: string | null
        id: number
        key: string
        rollout_percentage?: number | null
        updated_at?: string | null
    }
    FeatureFlagUpdate: {
        actor_targets?: Array<string>
        description?: string | null
        enabled: boolean
        expires_at?: string | null
        rollout_percentage?: number | null
    }
    FinancialFactReverseCreate: {
        occurred_at: string
        reason: string
    }
    FreshnessStatusEnum: 'FRESH' | 'DELAYED' | 'STALE' | 'DEGRADED'
    HTTPValidationError: {
        detail?: Array<OpenAPISchemas['ValidationError']>
    }
    ImportConfirmRequest: {
        selected_row_public_ids?: Array<string>
        session_public_id: string
    }
    ImportConfirmResponse: {
        account_public_id: string
        event_count: number
        position_count: number
        posting_count: number
        schema_version?: 1
        selected_row_count: number
        session_public_id: string
        source_ids: OpenAPISchemas['ImportConfirmSourceIds']
        status: 'COMPLETED' | 'COMPLETED_NOOP'
    }
    ImportConfirmSourceIds: {
        event_public_ids?: Array<string>
        position_public_ids?: Array<string>
        posting_public_ids?: Array<string>
    }
    ImportIssue: {
        code: string
        field?: string | null
        message: string
    }
    ImportPreviewRow: {
        errors?: Array<OpenAPISchemas['ImportIssue']>
        is_valid: boolean
        normalized_values: Record<string, unknown>
        public_id: string
        raw_values: Record<string, unknown>
        row_number: number
        warnings?: Array<OpenAPISchemas['ImportIssue']>
    }
    ImportSessionResponse: {
        account_public_id: string
        adapter_kind: 'GENERIC_BOOTSTRAP' | 'IBKR_FLEX_XML_V1'
        confirm_available?: boolean
        error?: OpenAPISchemas['ImportIssue'] | null
        error_rows: number
        expires_at: string
        file_format: 'CSV_UTF8' | 'XLSX' | 'XML'
        rows?: Array<OpenAPISchemas['ImportPreviewRow']>
        schema_version?: 1
        session_public_id: string
        source_preview?: Record<string, unknown> | null
        status: 'UPLOADING' | 'PREVIEW_READY' | 'CONFIRMING' | 'COMPLETED' | 'COMPLETED_NOOP' | 'CONFLICTED' | 'FAILED' | 'EXPIRED'
        total_rows: number
        valid_rows: number
        warning_rows: number
    }
    ImprovementChoice: {
        action: 'KEEP' | 'REPLACE' | 'NONE'
        expected_active_public_id?: string | null
        text?: string | null
    }
    ImprovementOut: {
        current: OpenAPISchemas['ImprovementVersionOut']
        origin_weekly_check_public_id: string
        public_id: string
        recorded_at: string
        versions: Array<OpenAPISchemas['ImprovementVersionOut']>
    }
    ImprovementRevision: {
        expected_version: number
        reason: string
        text: string
    }
    ImprovementVersionOut: {
        change_kind: 'CREATE' | 'REVISE' | 'SUPERSEDE' | 'WITHDRAW'
        public_id: string
        reason: string
        recorded_at: string
        status: 'ACTIVE' | 'SUPERSEDED' | 'WITHDRAWN'
        superseded_by_public_id: string | null
        text: string
        version_no: number
    }
    ImprovementsListOut: {
        active: OpenAPISchemas['ImprovementOut'] | null
        history: Array<OpenAPISchemas['ImprovementOut']>
    }
    ImpulseCreate: {
        backfill?: OpenAPISchemas['Backfill'] | null
        contrarian_answer: 'WOULD_BUY' | 'WOULD_NOT_BUY' | 'UNSURE'
        cooldown_hours?: number
        intended_action: 'BUY' | 'ADD' | 'SELL' | 'REDUCE' | 'SHORT' | 'OTHER'
        intent_note?: string
        market: 'US' | 'HK' | 'CRYPTO' | 'OTHER'
        seen_price?: OpenAPISchemas['SeenPrice-Input'] | null
        symbol: string
        trigger_note?: string
        trigger_type: 'SURGE_CHASE' | 'DIP_BUY' | 'PANIC_STOP' | 'SOCIAL_MEDIA' | 'NEWS' | 'OTHER'
    }
    ImpulseDetail: {
        backfill_reason: string
        contrarian_answer: 'WOULD_BUY' | 'WOULD_NOT_BUY' | 'UNSURE'
        current: OpenAPISchemas['ImpulseVersionOut']
        display_state: 'COOLING' | 'AWAITING_REVIEW' | 'ABANDONED' | 'EXECUTED' | 'EXECUTED_LINK_INACTIVE' | 'EXECUTED_PENDING_LINK' | 'ARCHIVED_UNREVIEWED' | 'WITHDRAWN'
        entry_mode: 'LIVE' | 'BACKFILL'
        is_late_reviewed: boolean
        manual_prices: Array<OpenAPISchemas['ManualPriceOut']>
        occurred_at: string
        public_id: string
        recorded_at: string
        reviewed_before_cooldown_end: boolean | null
        versions: Array<OpenAPISchemas['ImpulseVersionOut']>
    }
    ImpulseReview: {
        expected_version: number
        judgement?: 'RIGHT' | 'WRONG' | 'UNCLEAR' | null
        outcome: 'ABANDONED' | 'EXECUTED' | 'EXECUTED_PENDING_LINK'
        pending_link_note?: string
        position_event_public_ids?: Array<string>
        reason?: string
        review_note?: string
    }
    ImpulseRevision: {
        clear_seen_price?: boolean
        cooldown_until?: string | null
        expected_version: number
        intended_action?: 'BUY' | 'ADD' | 'SELL' | 'REDUCE' | 'SHORT' | 'OTHER' | null
        intent_note?: string | null
        market?: 'US' | 'HK' | 'CRYPTO' | 'OTHER' | null
        reason: string
        seen_price?: OpenAPISchemas['SeenPrice-Input'] | null
        symbol?: string | null
        trigger_note?: string | null
        trigger_type?: 'SURGE_CHASE' | 'DIP_BUY' | 'PANIC_STOP' | 'SOCIAL_MEDIA' | 'NEWS' | 'OTHER' | null
    }
    ImpulseSummary: {
        active_link_count: number
        backfill_reason: string
        contrarian_answer: 'WOULD_BUY' | 'WOULD_NOT_BUY' | 'UNSURE'
        cooldown_until: string
        display_state: 'COOLING' | 'AWAITING_REVIEW' | 'ABANDONED' | 'EXECUTED' | 'EXECUTED_LINK_INACTIVE' | 'EXECUTED_PENDING_LINK' | 'ARCHIVED_UNREVIEWED' | 'WITHDRAWN'
        entry_mode: 'LIVE' | 'BACKFILL'
        intended_action: 'BUY' | 'ADD' | 'SELL' | 'REDUCE' | 'SHORT' | 'OTHER'
        intent_note: string
        is_late_reviewed: boolean
        judgement: 'RIGHT' | 'WRONG' | 'UNCLEAR' | null
        link_count: number
        market: 'US' | 'HK' | 'CRYPTO' | 'OTHER'
        occurred_at: string
        pending_link_note: string
        public_id: string
        recorded_at: string
        review_note: string
        reviewed_before_cooldown_end: boolean | null
        seen_price: OpenAPISchemas['SeenPrice-Output'] | null
        status: 'OPEN' | 'ABANDONED' | 'EXECUTED' | 'EXECUTED_PENDING_LINK' | 'ARCHIVED_UNREVIEWED' | 'WITHDRAWN'
        symbol: string
        trigger_note: string
        trigger_type: 'SURGE_CHASE' | 'DIP_BUY' | 'PANIC_STOP' | 'SOCIAL_MEDIA' | 'NEWS' | 'OTHER'
        version_no: number
    }
    ImpulseVersionOut: {
        change_kind: 'CREATE' | 'REVISE' | 'REVIEW' | 'REVISE_REVIEW' | 'ARCHIVE_UNREVIEWED' | 'WITHDRAW'
        cooldown_until: string
        intended_action: 'BUY' | 'ADD' | 'SELL' | 'REDUCE' | 'SHORT' | 'OTHER'
        intent_note: string
        judgement: 'RIGHT' | 'WRONG' | 'UNCLEAR' | null
        links: Array<OpenAPISchemas['TradeLinkOut']>
        market: 'US' | 'HK' | 'CRYPTO' | 'OTHER'
        pending_link_note: string
        public_id: string
        reason: string
        recorded_at: string
        review_note: string
        seen_price: OpenAPISchemas['SeenPrice-Output'] | null
        status: 'OPEN' | 'ABANDONED' | 'EXECUTED' | 'EXECUTED_PENDING_LINK' | 'ARCHIVED_UNREVIEWED' | 'WITHDRAWN'
        symbol: string
        trigger_note: string
        trigger_type: 'SURGE_CHASE' | 'DIP_BUY' | 'PANIC_STOP' | 'SOCIAL_MEDIA' | 'NEWS' | 'OTHER'
        version_no: number
    }
    InboxSeverityEnum: 'INFO' | 'NOTICE' | 'WARNING' | 'CRITICAL'
    IntegrationCredentialActiveUpdate: {
        is_active: boolean
    }
    IntegrationCredentialResponse: {
        created_at?: string | null
        credential_key: string
        description?: string | null
        id: number
        is_active: boolean
        is_configured: boolean
        masked_value?: string | null
        provider_key: string
        updated_at?: string | null
    }
    IntegrationCredentialUpdate: {
        description?: string | null
        is_active?: boolean | null
        secret_value: string
    }
    InvitationCreate: {
        expires_in_hours?: number
    }
    InvitationCreatedResponse: {
        code: string
        created_at: string
        expires_at: string
        public_id: string
        redeemed_at?: string | null
        revoked_at?: string | null
    }
    InvitationResponse: {
        created_at: string
        expires_at: string
        public_id: string
        redeemed_at?: string | null
        revoked_at?: string | null
    }
    JobRunStatus: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'RETRYING' | 'CANCELLED'
    JournalContextRail: {
        quick_filters?: Array<OpenAPISchemas['ContextRailQuickFilter']>
        related_items?: Array<OpenAPISchemas['RelatedContextItem']>
        selected_object?: OpenAPISchemas['JournalContextRailSelectedObject'] | null
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
        weekly_discipline_snapshot?: OpenAPISchemas['JournalWeeklyDisciplineSnapshot'] | null
    }
    JournalContextRailSelectedObject: {
        href: string
        object_type: 'TRADING_POSITION' | 'POSITION_EVENT' | 'ACCOUNT'
        public_id: string
        subtitle?: string | null
        title: string
    }
    JournalEntryCreate: {
        content: string
        date: string
    }
    JournalEntryResponse: {
        content: string
        created_at: string
        date: string
        id: number
        updated_at: string | null
        user_id: number
    }
    JournalEntryUpdate: {
        content?: string | null
    }
    JournalLinkedObjectRef: {
        href: string
        label: string
        object_type: 'TRADING_POSITION' | 'POSITION_EVENT' | 'ACCOUNT'
        public_id: string
    }
    JournalReviewInbox: {
        counts: OpenAPISchemas['ReviewInboxCounts']
        items?: Array<OpenAPISchemas['JournalReviewInboxItem']>
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    JournalReviewInboxAction: {
        href: string
        kind: 'OPEN_POSITION_DETAIL' | 'START_REVIEW' | 'COMPLETE_THESIS'
        label: string
    }
    JournalReviewInboxItem: {
        due_at?: string | null
        kind: 'MISSING_THESIS' | 'MISSING_REVIEW' | 'CHECKLIST_MISS' | 'LOSING_STREAK'
        linked_object: OpenAPISchemas['JournalLinkedObjectRef']
        occurred_at: string
        public_id: string
        reason: string
        recommended_action: OpenAPISchemas['JournalReviewInboxAction']
        severity: OpenAPISchemas['InboxSeverityEnum']
        summary: string
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    JournalSummaryBar: {
        period_label: string
        priority_alert_count: number
        review_completion_rate?: number | null
        trade_count: number
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    JournalTimelineEventCard: {
        account?: OpenAPISchemas['TimelineAccountRef'] | null
        checklist_summary?: string | null
        confidence?: number | null
        emotion?: string | null
        event_public_id: string
        event_type: 'OPEN' | 'ADD' | 'REDUCE' | 'CLOSE' | 'REVIEW_COMPLETED' | 'CHECKLIST_MISS' | 'LOSING_STREAK_ALERT'
        execution_drift?: OpenAPISchemas['ExecutionDriftSummary'] | null
        headline: string
        href: string
        impact_value?: OpenAPISchemas['TimelineImpactValue'] | null
        instrument: OpenAPISchemas['TimelineInstrumentRef']
        invalidation_excerpt?: string | null
        occurred_at: string
        summary: string
        tags?: Array<string>
        thesis_excerpt?: string | null
        thread_public_id: string
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    JournalTimelineFeed: {
        active_view: 'ALL' | 'TRADING' | 'REVIEW' | 'EXCEPTION'
        groups?: Array<OpenAPISchemas['JournalTimelineGroup']>
        next_cursor?: string | null
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    JournalTimelineGroup: {
        group_key: string
        group_label: string
        group_type: OpenAPISchemas['TimelineGroupTypeEnum']
        items?: Array<OpenAPISchemas['JournalTimelineEventCard']>
    }
    JournalTimelineHomeData: {
        context_rail: OpenAPISchemas['JournalContextRail']
        page_state: OpenAPISchemas['TimelineHomePageStateEnum']
        review_inbox: OpenAPISchemas['JournalReviewInbox']
        summary_bar: OpenAPISchemas['JournalSummaryBar']
        timeline: OpenAPISchemas['JournalTimelineFeed']
    }
    JournalTimelineHomeResponse: {
        data: OpenAPISchemas['JournalTimelineHomeData']
        meta: OpenAPISchemas['JournalTrustMeta']
    }
    JournalTrustMeta: {
        as_of: string
        freshness: OpenAPISchemas['FreshnessStatusEnum']
        generated_at?: string | null
        maturity?: OpenAPISchemas['MaturityEnum'] | null
        note?: string | null
        source: 'MANUAL' | 'IMPORTED' | 'DERIVED'
        source_refs?: Array<string>
        value_status?: OpenAPISchemas['ValueStatusEnum'] | null
    }
    JournalWeeklyDisciplineSnapshot: {
        headline: string
        summary: string
        trust?: OpenAPISchemas['JournalTrustMeta'] | null
    }
    ManualPriceCreate: {
        currency: 'USD' | 'HKD' | 'USDT'
        kind: 'PRICE_OBSERVATION' | 'TOUCH_CONFIRMATION'
        observed_date: string
        price?: number | string | null
        source_note: string
        touch_result?: 'TOUCHED' | 'NOT_TOUCHED' | null
    }
    ManualPriceOut: {
        currency: 'USD' | 'HKD' | 'USDT'
        evaluation_public_id: string | null
        impulse_public_id: string
        kind: 'PRICE_OBSERVATION' | 'TOUCH_CONFIRMATION'
        observed_date: string
        price: string | null
        public_id: string
        reason: string
        recorded_at: string
        revision_of: string | null
        source_note: string
        superseded_by: string | null
        touch_result: 'TOUCHED' | 'NOT_TOUCHED' | null
        withdrawn: boolean
    }
    ManualPriceRevision: {
        currency: 'USD' | 'HKD' | 'USDT'
        kind: 'PRICE_OBSERVATION' | 'TOUCH_CONFIRMATION'
        observed_date: string
        price?: number | string | null
        reason: string
        source_note: string
        touch_result?: 'TOUCHED' | 'NOT_TOUCHED' | null
    }
    ManualPriceWithdraw: {
        reason: string
    }
    MaturityEnum: 'INSUFFICIENT_SAMPLE' | 'EARLY_SIGNAL' | 'STABLE'
    MirrorOut: {
        active_improvement: OpenAPISchemas['ImprovementOut'] | null
        generated_at: string
        market: 'US' | 'HK' | 'CRYPTO' | 'OTHER'
        min_sample_for_ratio: number
        past_impulses: Array<OpenAPISchemas['ImpulseSummary']>
        price_outcomes: Array<OpenAPISchemas['PriceOutcomeSummary']> | null
        related_trades: Array<OpenAPISchemas['TradeRef']>
        related_trades_note?: string | null
        review_counts: OpenAPISchemas['ReviewCounts']
        symbol: string
    }
    OpenPositionExistsDetail: {
        code: 'OPEN_POSITION_EXISTS'
        message: string
        position_public_id: string
    }
    PasswordChangeRequest: {
        current_password: string
        new_password: string
    }
    PasswordChangeResponse: {
        active_sessions_revoked: boolean
        message: string
    }
    PlatformSettingResponse: {
        created_at?: string | null
        description?: string | null
        id: number
        key: string
        updated_at?: string | null
        value?: string | null
    }
    PlatformSettingUpdate: {
        description?: string | null
        value?: string | null
    }
    PositionCreate: {
        account_id: number
        asset_metadata: OpenAPISchemas['PositionInstrumentIdentityCreate']
        asset_type: string
        checklist_responses?: Record<string, unknown> | null
        direction: OpenAPISchemas['PositionDirectionEnum']
        entry_confidence?: number | null
        entry_emotion?: string | null
        entry_price: number | string
        entry_reason?: string | null
        entry_time: string
        exchange_code: string
        fee_amount?: number | string
        fee_currency?: string | null
        planned_entry_price?: number | string | null
        planned_stop_loss?: number | string | null
        planned_take_profit?: Array<Record<string, unknown>> | null
        quantity: number | string
        strategy_id?: number | null
        symbol: string
    }
    PositionCreateConflictResponse: {
        detail: OpenAPISchemas['OpenPositionExistsDetail'] | OpenAPISchemas['AmbiguousOpenPositionDetail']
    }
    PositionDirection: 'LONG' | 'SHORT'
    PositionDirectionEnum: 'LONG' | 'SHORT'
    PositionInstrumentIdentityCreate: {
        core_type: string
        currency: string
        instrument: string
        market: string
    }
    PositionListResponse: {
        account_id: number | null
        asset_metadata?: OpenAPISchemas['AssetMetadataResponse'] | null
        asset_type?: string | null
        average_entry_price: string | null
        batches?: Array<OpenAPISchemas['TradeBatchResponse']>
        closed_at: string | null
        created_at: string
        direction: OpenAPISchemas['PositionDirectionEnum']
        exchange: string
        id: number
        opened_at: string
        public_id: string
        realized_pnl: string
        status: OpenAPISchemas['PositionStatusEnum']
        symbol: string
        total_quantity: string
        truth_position_public_id?: string | null
    }
    PositionResearchLinkCreate: {
        archive_url?: string | null
        brief_date?: string | null
        brief_id: string
        brief_title?: string | null
        coverage_date?: string | null
        excerpt: string
        locator?: string
        personal_plan?: string
        position_event_public_id?: string | null
        published_at?: string | null
        source_revision?: string | null
    }
    PositionResearchLinkResponse: {
        archive_url: string
        brief_date: string
        brief_id: string
        brief_title: string
        coverage_date?: string | null
        created_at: string
        excerpt: string
        is_plan_retroactive: boolean
        linked_at: string
        locator: string
        personal_plan: string
        position_event_public_id?: string | null
        public_id: string
        published_at?: string | null
        source_revision?: string | null
        source_system?: 'FINHUB'
        target_trade_time: string
        timing_status: 'AVAILABLE_BEFORE_TRADE' | 'RETROACTIVE' | 'UNKNOWN_TIMING'
        trading_position_public_id: string
        updated_at: string
    }
    PositionResearchLinkUpdate: {
        excerpt?: string | null
        locator?: string | null
        personal_plan?: string | null
    }
    PositionResponse: {
        account_id: number | null
        asset_metadata?: OpenAPISchemas['AssetMetadataResponse'] | null
        asset_type?: string | null
        average_entry_price: string | null
        batches?: Array<OpenAPISchemas['TradeBatchResponse']>
        checklist_completed_at?: string | null
        checklist_responses?: Record<string, unknown> | null
        closed_at: string | null
        created_at: string
        direction: OpenAPISchemas['PositionDirectionEnum']
        drift_analysis?: Record<string, unknown> | null
        exchange: string
        id: number
        lessons: Array<string>
        opened_at: string
        planned_entry_price?: string | null
        planned_stop_loss?: string | null
        planned_take_profit?: Array<Record<string, unknown>> | null
        public_id: string
        rating: number | null
        realized_pnl: string
        screenshots: Array<string>
        status: OpenAPISchemas['PositionStatusEnum']
        strategy_id: number | null
        symbol: string
        total_quantity: string
        trade_review: string | null
        truth_position_public_id?: string | null
        updated_at: string | null
        user_id: number
    }
    PositionStatusEnum: 'OPEN' | 'CLOSED'
    PositionUpdate: {
        checklist_responses?: Record<string, unknown> | null
        lessons?: Array<string> | null
        planned_entry_price?: number | string | null
        planned_stop_loss?: number | string | null
        planned_take_profit?: Array<Record<string, unknown>> | null
        rating?: number | null
        screenshots?: Array<string> | null
        strategy_id?: number | null
        trade_review?: string | null
    }
    PriceEvaluationOut: {
        algorithm: string
        evaluated_at: string
        evaluation_snapshot: Record<string, unknown>
        impulse_public_id?: string | null
        impulse_version_no: number
        kind: string
        public_id: string
        reason_code: string
        result: string
    }
    PriceOutcomeSummary: {
        days: 7 | 30
        down: number
        flat: number
        manual_count: number
        ratios: Record<string, number> | null
        sample_count: number
        unknown: number
        up: number
    }
    RelatedContextItem: {
        href: string
        label: string
    }
    ResearchAdjacentBrief: {
        claim?: string | null
        date: string
        id: string
        label: string
        title: string
    }
    ResearchBriefDetailResponse: {
        archive_base_url: string
        archive_path: string
        archive_url: string
        call?: OpenAPISchemas['ResearchCall'] | null
        content_markdown: string
        content_sha256: string
        coverage_date?: string | null
        date: string
        fetched_at: string
        generated_at: string
        id: string
        label: string
        next?: OpenAPISchemas['ResearchAdjacentBrief'] | null
        prev?: OpenAPISchemas['ResearchAdjacentBrief'] | null
        published_at?: string | null
        revision: number
        schema_version: string
        session: 'morning' | 'preopen' | 'intraday' | 'afterhours'
        source_path: string
        source_revision?: string | null
        source_system?: 'FINHUB'
        stale?: boolean
        structured: boolean
        summary: string
        title: string
        type: 'morning' | 'preopen'
    }
    ResearchBriefSummary: {
        archive_path: string
        archive_url: string
        call?: OpenAPISchemas['ResearchCall'] | null
        content_sha256: string
        coverage_date?: string | null
        date: string
        id: string
        label: string
        published_at?: string | null
        revision: number
        session: 'morning' | 'preopen' | 'intraday' | 'afterhours'
        source_path: string
        structured: boolean
        summary: string
        title: string
        type: 'morning' | 'preopen'
    }
    ResearchCall: {
        basis?: string
        claim: string
        confidence: 'high' | 'medium' | 'low'
        confidence_label: string
        falsifier?: string
        review?: string
        reviewed_at?: string | null
        verdict: 'pending' | 'hit' | 'partial' | 'mixed' | 'missed' | 'falsified' | 'logged'
        verdict_label: string
    }
    ResearchExecutionCheckCreate: {
        brief_date?: string | null
        brief_id: string
        coverage_date?: string | null
        excerpt: string
        execution_status: 'FOLLOWED' | 'NO_ACTION_PLANNED' | 'DEVIATED' | 'ADJUSTED_WITH_REASON' | 'MISSED_EXECUTION' | 'INSUFFICIENT_EVIDENCE'
        linked_position_public_ids?: Array<string>
        next_improvement?: string
        personal_plan?: string
        plan_timing?: 'PRE_TRADE' | 'POST_HOC'
        reflection_note?: string
        source_revision?: string | null
        subject_label?: string
    }
    ResearchExecutionCheckResponse: {
        brief_date: string
        brief_id: string
        checked_at: string
        coverage_date?: string | null
        created_at: string
        excerpt: string
        execution_status: 'FOLLOWED' | 'NO_ACTION_PLANNED' | 'DEVIATED' | 'ADJUSTED_WITH_REASON' | 'MISSED_EXECUTION' | 'INSUFFICIENT_EVIDENCE'
        linked_position_public_ids: Array<string>
        next_improvement: string
        personal_plan: string
        plan_timing: 'PRE_TRADE' | 'POST_HOC'
        public_id: string
        reflection_note: string
        source_revision?: string | null
        source_system?: 'FINHUB'
        subject_label: string
        updated_at: string
    }
    ResearchExecutionCheckUpdate: {
        excerpt?: string | null
        execution_status?: 'FOLLOWED' | 'NO_ACTION_PLANNED' | 'DEVIATED' | 'ADJUSTED_WITH_REASON' | 'MISSED_EXECUTION' | 'INSUFFICIENT_EVIDENCE' | null
        linked_position_public_ids?: Array<string> | null
        next_improvement?: string | null
        personal_plan?: string | null
        plan_timing?: 'PRE_TRADE' | 'POST_HOC' | null
        reflection_note?: string | null
        subject_label?: string | null
    }
    ResearchFeedCounts: {
        pending_review: number
        read_only: number
        structured: number
        total: number
        verdicts?: Record<string, number>
        with_call: number
    }
    ResearchFeedIndexResponse: {
        archive_base_url: string
        briefs?: Array<OpenAPISchemas['ResearchBriefSummary']>
        counts?: OpenAPISchemas['ResearchFeedCounts'] | null
        error_message?: string | null
        fetched_at?: string | null
        generated_at?: string | null
        latest?: OpenAPISchemas['ResearchBriefSummary'] | null
        schema_version?: string | null
        source_revision?: string | null
        source_system?: 'FINHUB'
        stale?: boolean
        status: 'READY' | 'STALE' | 'UNCONFIGURED' | 'UNAVAILABLE'
    }
    ReviewCounts: {
        abandoned: number
        executed: number
        executed_during_cooldown: number
        executed_link_inactive: number
        executed_pending_link: number
        late_reviewed: number
        ratios: Record<string, number> | null
        reviewed_total: number
        unreviewed: number
    }
    ReviewInboxCounts: {
        high_priority: number
        total: number
    }
    "SeenPrice-Input": {
        currency: 'USD' | 'HKD' | 'USDT'
        price: number | string
        source: string
    }
    "SeenPrice-Output": {
        currency: 'USD' | 'HKD' | 'USDT'
        price: string
        source: string
    }
    StrategyCreate: {
        checklist_items?: Array<Record<string, unknown>> | null
        description?: string | null
        entry_rules?: string | null
        exit_rules?: string | null
        name: string
        risk_rules?: string | null
        symbols?: Array<string> | null
    }
    StrategyResponse: {
        checklist_items?: Array<Record<string, unknown>> | null
        created_at: string
        description: string | null
        entry_rules: string | null
        exit_rules: string | null
        id: number
        name: string
        risk_rules: string | null
        status: OpenAPISchemas['StrategyStatusEnum']
        symbols: Array<string>
        updated_at: string | null
        user_id: number
    }
    StrategyStatus: 'ACTIVE' | 'PAUSED' | 'ARCHIVED'
    StrategyStatusEnum: 'ACTIVE' | 'PAUSED' | 'ARCHIVED'
    StrategyUpdate: {
        checklist_items?: Array<Record<string, unknown>> | null
        description?: string | null
        entry_rules?: string | null
        exit_rules?: string | null
        name?: string | null
        risk_rules?: string | null
        status?: OpenAPISchemas['StrategyStatusEnum'] | null
        symbols?: Array<string> | null
    }
    SystemSettingResponse: {
        description?: string | null
        key: string
        updated_at?: string | null
        value?: string | null
    }
    SystemSettingUpdate: {
        description?: string | null
        value?: string | null
    }
    TimelineAccountRef: {
        label: string
        public_id: string
    }
    TimelineGroupTypeEnum: 'DAY' | 'WEEK_BUCKET'
    TimelineHomePageStateEnum: 'ZERO' | 'EMPTY_CONFIGURED' | 'SMALL_DATA' | 'READY'
    TimelineImpactValue: {
        amount?: number | null
        currency?: string | null
        percentage?: number | null
    }
    TimelineInstrumentRef: {
        asset_label: string
        href: string
        instrument_label: string
        symbol: string
    }
    Token: {
        access_token: string
        token_type?: string
    }
    TradeBatchCreate: {
        confidence?: number | null
        emotion?: string | null
        price: number | string
        quantity: number | string
        reason?: string | null
        time: string
        type: OpenAPISchemas['BatchTypeEnum']
    }
    TradeBatchResponse: {
        confidence: number | null
        created_at: string
        emotion: string | null
        id: number
        pnl: string | null
        position_id: number
        price: string
        public_id: string
        quantity: string
        reason: string | null
        time: string
        type: OpenAPISchemas['BatchTypeEnum']
    }
    TradeBatchUpdate: {
        confidence?: number | null
        emotion?: string | null
        price?: number | string | null
        quantity?: number | string | null
        reason?: string | null
        time?: string | null
    }
    TradeCandidateOut: {
        account_name: string
        account_public_id: string
        currency: string
        event_time: string
        event_type: string
        position_event_public_id: string
        price: string
        quantity: string
        symbol: string
        trading_position_public_id: string
    }
    TradeLinkOut: {
        account_public_id: string
        active: boolean
        event_time: string
        event_type: string
        inactive_reason?: 'REVERSED' | 'POSITION_VOID' | 'MISSING' | null
        position_event_public_id: string
        symbol_matches?: boolean
        trading_position_public_id: string
    }
    TradeRef: {
        account_name: string
        account_public_id: string
        currency: string
        event_time: string
        event_type: string
        position_event_public_id: string
        price: string
        quantity: string
        symbol: string
        trading_position_public_id: string
    }
    TradingAccountCreate: {
        account_type?: string | null
        broker: string
        currency?: string
        description?: string | null
        initial_balance?: number | string | null
        name: string
    }
    TradingAccountResponse: {
        account_type: string | null
        accounting_health: string
        broker: string
        created_at: string
        currency: string
        description: string | null
        id: number
        initial_balance: string | null
        is_active: boolean
        journal_balance: string
        journal_balance_trusted: boolean
        name: string
        public_id: string
        trade_source_state: string
        updated_at: string | null
        user_id: number
    }
    TradingAccountUpdate: {
        account_type?: string | null
        broker?: string | null
        currency?: string | null
        description?: string | null
        name?: string | null
    }
    TradingPositionDividendCreate: {
        amount: number | string
        currency?: string
        effect?: OpenAPISchemas['CashDividendEffectEnum']
        fx_rate_to_account_ccy?: number | string
        note?: string | null
        occurred_at: string
    }
    TradingPositionEventNarrativeUpdate: {
        checklist_snapshot?: Record<string, unknown> | null
        confidence?: number | null
        disconfirming_evidence?: string | null
        edge_source?: string | null
        emotion?: string | null
        expected_holding_period?: string | null
        invalidation_rule?: string | null
        note?: string | null
        planned_exit_rule?: string | null
        reason?: string | null
        sizing_rationale?: string | null
        thesis?: string | null
    }
    TradingPositionLifecycleResponse: {
        data: Record<string, unknown>
        meta: OpenAPISchemas['TrustMeta']
    }
    TradingPositionTradeEventCreate: {
        confidence?: number | null
        currency?: string
        emotion?: string | null
        event_type: OpenAPISchemas['TradingPositionTradeEventTypeEnum']
        fee_amount?: number | string
        fee_currency?: string | null
        fx_rate_to_account_ccy?: number | string
        note?: string | null
        occurred_at: string
        price: number | string
        quantity: number | string
        reason?: string | null
    }
    TradingPositionTradeEventReverseCreate: {
        note?: string | null
        occurred_at: string
        reason: string
    }
    TradingPositionTradeEventTypeEnum: 'ADD' | 'REDUCE' | 'CLOSE'
    TradingPositionVoidCreate: {
        occurred_at: string
        reason: string
    }
    TransactionCreate: {
        amount: number | string
        currency?: string
        date: string
        description?: string | null
        type: string
    }
    TransactionResponse: {
        account_id: number
        amount: string
        created_at: string
        currency?: string
        date: string
        description?: string | null
        id: number
        public_id: string
        request_id?: string | null
        reversal_reason?: string | null
        reversed_by_transaction_public_id?: string | null
        reverses_transaction_public_id?: string | null
        type: string
        updated_at: string | null
    }
    TrustMeta: {
        as_of: string
        freshness: OpenAPISchemas['FreshnessStatusEnum']
        generated_at?: string | null
        maturity?: OpenAPISchemas['MaturityEnum'] | null
        note?: string | null
        source: OpenAPISchemas['DataSourceEnum']
        source_refs?: Array<string>
        value_status?: OpenAPISchemas['ValueStatusEnum'] | null
    }
    UserCreate: {
        email: string
        invite_code: string
        password: string
        timezone: string
    }
    UserProfileUpdate: {
        locale?: string | null
        timezone?: string | null
    }
    UserResponse: {
        created_at: string
        email: string
        id: number
        is_active: boolean
        last_login_at?: string | null
        locale?: string | null
        public_id: string
        role: string
        status: string
        timezone?: string | null
    }
    UserSettingsResponse: {
        display_currency?: 'USD'
        id: number
        theme: string
        up_color?: string
        user_id: number
    }
    UserSettingsUpdate: {
        display_currency?: 'USD'
        theme?: string | null
        up_color?: string | null
    }
    ValidationError: {
        ctx?: Record<string, unknown>
        input?: unknown
        loc: Array<string | number>
        msg: string
        type: string
    }
    ValuationAccount: {
        broker: string
        latest: OpenAPISchemas['ValuationResponse'] | null
        name: string
        public_id: string
        stale: boolean
    }
    ValuationCreate: {
        amount: number | string
        as_of: string
        currency: 'USD' | 'HKD' | 'USDT'
        note?: string
    }
    ValuationExport: {
        accounts: Array<Record<string, unknown>>
        exported_at: string
        format: 'account-valuations.v1'
        sha256: string
        snapshot_count: number
        snapshots: Array<OpenAPISchemas['ValuationResponse']>
    }
    ValuationOverview: {
        accounts: Array<OpenAPISchemas['ValuationAccount']>
        generated_at: string
        missing_account_count: number
        stale_account_count: number
        stale_after_days: number
        subtotals: Array<OpenAPISchemas['ValuationSubtotal']>
    }
    ValuationResponse: {
        account_public_id: string
        amount: string
        as_of: string
        currency: 'USD' | 'HKD' | 'USDT'
        note: string
        public_id: string
        recorded_at: string
        revision_of: string | null
        revision_reason: string
        source: 'MANUAL'
        superseded_by: string | null
    }
    ValuationRevision: {
        amount: number | string
        as_of: string
        currency: 'USD' | 'HKD' | 'USDT'
        note?: string
        reason: string
    }
    ValuationSubtotal: {
        account_count: number
        amount: string
        currency: 'USD' | 'HKD' | 'USDT'
        newest_as_of: string
        oldest_as_of: string
    }
    ValueStatusEnum: 'ESTIMATED' | 'FINAL'
    WeekBoundsOut: {
        ends_at: string
        starts_at: string
        timezone: string
        week_start: string
    }
    WeeklyCheckCreate: {
        improvement: OpenAPISchemas['ImprovementChoice']
        mode: 'FULL' | 'QUICK_NO_CHANGE'
        recurring_issue?: string
        week_start: string
        went_well?: string
    }
    WeeklyCheckDetail: {
        current: OpenAPISchemas['WeeklyCheckVersionOut']
        public_id: string
        recorded_at: string
        versions: Array<OpenAPISchemas['WeeklyCheckVersionOut']>
        week: OpenAPISchemas['WeekBoundsOut']
    }
    WeeklyCheckRestore: {
        expected_version: number
        reason: string
    }
    WeeklyCheckRevision: {
        expected_version: number
        improvement: OpenAPISchemas['ImprovementChoice']
        mode: 'FULL' | 'QUICK_NO_CHANGE'
        reason: string
        recurring_issue?: string
        went_well?: string
    }
    WeeklyCheckVersionOut: {
        change_kind: 'CREATE' | 'REVISE' | 'WITHDRAW' | 'RESTORE'
        completion_mode: 'FULL' | 'QUICK_NO_CHANGE'
        improvement_public_id: string | null
        public_id: string
        reason: string
        recorded_at: string
        recurring_issue: string
        status: 'COMPLETED' | 'WITHDRAWN'
        summary_snapshot: Record<string, unknown>
        version_no: number
        went_well: string
    }
    WeeklyCurrentOut: {
        active_improvement: OpenAPISchemas['ImprovementOut'] | null
        check: OpenAPISchemas['WeeklyCheckDetail'] | null
        finhub_checks: Array<OpenAPISchemas['WeeklyFinhubCheckOut']>
        finhub_next_improvements: Array<string>
        generated_at: string
        impulses_due: Array<OpenAPISchemas['ImpulseSummary']>
        impulses_overdue: Array<OpenAPISchemas['ImpulseSummary']>
        impulses_this_week: OpenAPISchemas['WeeklyImpulsesSummaryOut']
        journal_entries: Array<OpenAPISchemas['WeeklyJournalEntryOut']>
        journal_entries_count: number
        latest_snapshots: OpenAPISchemas['ValuationOverview']
        open_positions: Array<OpenAPISchemas['WeeklyOpenPositionOut']>
        pending_reasons: Array<OpenAPISchemas['WeeklyTradeItemOut']>
        quick_eligible: OpenAPISchemas['WeeklyQuickEligibilityOut']
        trades: Array<OpenAPISchemas['WeeklyTradeItemOut']>
        unbooked: OpenAPISchemas['WeeklyUnbookedOut']
        week: OpenAPISchemas['WeekBoundsOut']
    }
    WeeklyFinhubCheckOut: {
        brief_date: string
        brief_id: string
        checked_at: string
        execution_status: string
        next_improvement: string
        public_id: string
        subject_label: string
    }
    WeeklyHistoryItemOut: {
        check: OpenAPISchemas['WeeklyCheckDetail'] | null
        missing: boolean
        week: OpenAPISchemas['WeekBoundsOut']
    }
    WeeklyImpulsesSummaryOut: {
        by_state: Record<string, number>
        total: number
    }
    WeeklyJournalEntryOut: {
        date: string
        excerpt: string
        id: number
    }
    WeeklyOpenPositionOut: {
        account_name: string
        account_public_id: string
        base_currency: string
        opened_at: string
        public_id: string
        side: string
        symbol: string
    }
    WeeklyQuickEligibilityOut: {
        blocking_reasons: Array<string>
        eligible: boolean
    }
    WeeklyTradeItemOut: {
        account_name: string
        account_public_id: string
        event_time: string
        event_type: string
        missing_reason: boolean
        position_event_public_id: string
        symbol: string
        trading_position_public_id: string
    }
    WeeklyUnbookedOut: {
        note: string
        pending_link_count: number
    }
    Withdraw: {
        expected_version: number
        reason: string
    }
}

export interface OpenAPIRequestBodies {
    'POST /api/account-valuations/accounts/{account_public_id}': OpenAPISchemas['ValuationCreate']
    'POST /api/account-valuations/{snapshot_public_id}/revisions': OpenAPISchemas['ValuationRevision']
    'POST /api/accounts': OpenAPISchemas['TradingAccountCreate']
    'PATCH /api/accounts/{account_id}': OpenAPISchemas['TradingAccountUpdate']
    'POST /api/accounts/{account_id}/opening-balance/reverse': OpenAPISchemas['FinancialFactReverseCreate']
    'POST /api/accounts/{account_id}/transactions': OpenAPISchemas['TransactionCreate']
    'POST /api/admin/invitations': OpenAPISchemas['InvitationCreate']
    'PUT /api/admin/platform/feature-flags/{key}': OpenAPISchemas['FeatureFlagUpdate']
    'PUT /api/admin/platform/integrations/{provider_key}/{credential_key}': OpenAPISchemas['IntegrationCredentialUpdate']
    'PATCH /api/admin/platform/integrations/{provider_key}/{credential_key}/active': OpenAPISchemas['IntegrationCredentialActiveUpdate']
    'PUT /api/admin/platform/settings/{key}': OpenAPISchemas['PlatformSettingUpdate']
    'PUT /api/admin/settings/{key}': OpenAPISchemas['SystemSettingUpdate']
    'PATCH /api/admin/users/{user_public_id}/active': OpenAPISchemas['AdminUserActiveUpdate']
    'PATCH /api/admin/users/{user_public_id}/role': OpenAPISchemas['AdminUserRoleUpdate']
    'POST /api/auth/change-password': OpenAPISchemas['PasswordChangeRequest']
    'POST /api/auth/login': OpenAPISchemas['Body_login_api_auth_login_post']
    'PATCH /api/auth/me': OpenAPISchemas['UserProfileUpdate']
    'POST /api/auth/register': OpenAPISchemas['UserCreate']
    'POST /api/daily': OpenAPISchemas['DailySummaryCreate']
    'PATCH /api/daily/{summary_date}': OpenAPISchemas['DailySummaryUpdate']
    'POST /api/decisions/improvements/{improvement_public_id}/revisions': OpenAPISchemas['ImprovementRevision']
    'POST /api/decisions/improvements/{improvement_public_id}/withdraw': OpenAPISchemas['Withdraw']
    'POST /api/decisions/impulses': OpenAPISchemas['ImpulseCreate']
    'POST /api/decisions/impulses/archive-overdue': OpenAPISchemas['ArchiveOverdue']
    'POST /api/decisions/impulses/{impulse_public_id}/manual-prices': OpenAPISchemas['ManualPriceCreate']
    'POST /api/decisions/impulses/{impulse_public_id}/reviews': OpenAPISchemas['ImpulseReview']
    'POST /api/decisions/impulses/{impulse_public_id}/revisions': OpenAPISchemas['ImpulseRevision']
    'POST /api/decisions/impulses/{impulse_public_id}/withdraw': OpenAPISchemas['Withdraw']
    'POST /api/decisions/manual-prices/{manual_price_public_id}/revisions': OpenAPISchemas['ManualPriceRevision']
    'POST /api/decisions/manual-prices/{manual_price_public_id}/withdraw': OpenAPISchemas['ManualPriceWithdraw']
    'POST /api/decisions/weekly': OpenAPISchemas['WeeklyCheckCreate']
    'POST /api/decisions/weekly/{weekly_check_public_id}/restore': OpenAPISchemas['WeeklyCheckRestore']
    'POST /api/decisions/weekly/{weekly_check_public_id}/revisions': OpenAPISchemas['WeeklyCheckRevision']
    'POST /api/decisions/weekly/{weekly_check_public_id}/withdraw': OpenAPISchemas['Withdraw']
    'POST /api/journal': OpenAPISchemas['JournalEntryCreate']
    'PATCH /api/journal/{entry_id}': OpenAPISchemas['JournalEntryUpdate']
    'POST /api/positions': OpenAPISchemas['PositionCreate']
    'PATCH /api/positions/batches/{batch_id}': OpenAPISchemas['TradeBatchUpdate']
    'POST /api/positions/import/confirm': OpenAPISchemas['ImportConfirmRequest']
    'POST /api/positions/import/ibkr-flex/upload': OpenAPISchemas['Body_upload_ibkr_flex_import_api_positions_import_ibkr_flex_upload_post']
    'POST /api/positions/import/upload': OpenAPISchemas['Body_upload_generic_import_api_positions_import_upload_post']
    'PATCH /api/positions/{position_id}': OpenAPISchemas['PositionUpdate']
    'POST /api/positions/{position_id}/batches': OpenAPISchemas['TradeBatchCreate']
    'POST /api/research/checks': OpenAPISchemas['ResearchExecutionCheckCreate']
    'PATCH /api/research/checks/{check_public_id}': OpenAPISchemas['ResearchExecutionCheckUpdate']
    'POST /api/research/cross-review/preview': OpenAPISchemas['CrossReviewPreviewRequest']
    'PATCH /api/research/links/{link_public_id}': OpenAPISchemas['PositionResearchLinkUpdate']
    'POST /api/research/positions/{position_public_id}/links': OpenAPISchemas['PositionResearchLinkCreate']
    'PATCH /api/settings': OpenAPISchemas['UserSettingsUpdate']
    'POST /api/strategies': OpenAPISchemas['StrategyCreate']
    'PATCH /api/strategies/{strategy_id}': OpenAPISchemas['StrategyUpdate']
    'POST /api/trading-positions/{position_public_id}/dividends': OpenAPISchemas['TradingPositionDividendCreate']
    'POST /api/trading-positions/{position_public_id}/dividends/{event_public_id}/reverse': OpenAPISchemas['FinancialFactReverseCreate']
    'POST /api/trading-positions/{position_public_id}/events': OpenAPISchemas['TradingPositionTradeEventCreate']
    'PATCH /api/trading-positions/{position_public_id}/events/{event_public_id}/narrative': OpenAPISchemas['TradingPositionEventNarrativeUpdate']
    'POST /api/trading-positions/{position_public_id}/events/{event_public_id}/reverse': OpenAPISchemas['TradingPositionTradeEventReverseCreate']
    'POST /api/trading-positions/{position_public_id}/void': OpenAPISchemas['TradingPositionVoidCreate']
    'POST /api/transactions/{transaction_id}/reverse': OpenAPISchemas['FinancialFactReverseCreate']
}

export const OPENAPI_STRING_MAX_LENGTHS = {
    Backfill: {
        reason: 300,
    },
    CrossReviewPreviewRequest: {
        check_public_id: 64,
        position_public_id: 64,
    },
    FinancialFactReverseCreate: {
        reason: 1000,
    },
    ImprovementChoice: {
        expected_active_public_id: 36,
        text: 300,
    },
    ImprovementRevision: {
        reason: 300,
        text: 300,
    },
    ImpulseCreate: {
        intent_note: 500,
        symbol: 32,
        trigger_note: 500,
    },
    ImpulseReview: {
        pending_link_note: 300,
        reason: 300,
        review_note: 1000,
    },
    ImpulseRevision: {
        intent_note: 500,
        reason: 300,
        symbol: 32,
        trigger_note: 500,
    },
    JournalEntryCreate: {
        content: 500,
    },
    JournalEntryUpdate: {
        content: 500,
    },
    ManualPriceCreate: {
        source_note: 200,
    },
    ManualPriceRevision: {
        reason: 300,
        source_note: 200,
    },
    ManualPriceWithdraw: {
        reason: 300,
    },
    PlatformSettingResponse: {
        key: 100,
    },
    PositionResearchLinkCreate: {
        archive_url: 500,
        brief_date: 10,
        brief_id: 80,
        brief_title: 300,
        coverage_date: 10,
        excerpt: 2000,
        locator: 160,
        personal_plan: 2000,
        position_event_public_id: 64,
        published_at: 64,
        source_revision: 64,
    },
    PositionResearchLinkUpdate: {
        excerpt: 2000,
        locator: 160,
        personal_plan: 2000,
    },
    ResearchExecutionCheckCreate: {
        brief_date: 10,
        brief_id: 80,
        coverage_date: 10,
        excerpt: 2000,
        next_improvement: 1000,
        personal_plan: 2000,
        reflection_note: 3000,
        source_revision: 64,
        subject_label: 80,
    },
    ResearchExecutionCheckUpdate: {
        excerpt: 2000,
        next_improvement: 1000,
        personal_plan: 2000,
        reflection_note: 3000,
        subject_label: 80,
    },
    "SeenPrice-Input": {
        source: 120,
    },
    "SeenPrice-Output": {
        source: 120,
    },
    StrategyCreate: {
        name: 100,
    },
    StrategyUpdate: {
        name: 100,
    },
    SystemSettingResponse: {
        key: 50,
    },
    TradingAccountCreate: {
        account_type: 50,
        broker: 50,
        currency: 10,
        name: 100,
    },
    TradingAccountUpdate: {
        account_type: 50,
        broker: 50,
        currency: 10,
        name: 100,
    },
    TradingPositionDividendCreate: {
        currency: 10,
    },
    TradingPositionTradeEventCreate: {
        currency: 10,
        fee_currency: 10,
    },
    TradingPositionTradeEventReverseCreate: {
        reason: 1000,
    },
    TradingPositionVoidCreate: {
        reason: 1000,
    },
    UserCreate: {
        timezone: 50,
    },
    UserProfileUpdate: {
        locale: 20,
        timezone: 50,
    },
    ValuationCreate: {
        note: 1000,
    },
    ValuationRevision: {
        note: 1000,
        reason: 500,
    },
    WeeklyCheckCreate: {
        recurring_issue: 1000,
        went_well: 1000,
    },
    WeeklyCheckRestore: {
        reason: 300,
    },
    WeeklyCheckRevision: {
        reason: 300,
        recurring_issue: 1000,
        went_well: 1000,
    },
    Withdraw: {
        reason: 300,
    },
} as const
