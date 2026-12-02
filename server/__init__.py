import json
import os
DATABASE_URL = os.getenv('DATABASE_URL', '').strip()
if not DATABASE_URL:
    raise RuntimeError('DATABASE_URL отсутствует: Nyan Wallet не запускается без постоянной PostgreSQL базы')
if not DATABASE_URL.startswith(('postgres://', 'postgresql://', 'postgresql+psycopg://')):
    raise RuntimeError('DATABASE_URL должен указывать на PostgreSQL')
from . import backend_app as backend_app
from .quote_reflection import register_quote_reflection
from .root_health import register_root_health
from .extended_features import register_extended_features
from .promo_notify import register_promo_notify
from .campaign_promos import register_campaign_promos
from .limited_promos import register_limited_promos
from .instant_notifications import register_instant_notifications
from .advanced_features import register_advanced_features
from .vip import register_vip
from .telegram_relay import register_telegram_relay
from .referral_fix import register_referral_fix
from .release_hardening import register_release_hardening
from .achievements import register_achievements
from .nyan_id import register_nyan_id
from .nyan_experience import register_nyan_experience
from .activity import register_activity
from .daily_tasks import register_daily_tasks
from .daily_tasks_defaults_v2 import register_daily_tasks_defaults_v2
from .daily_task_hooks import register_daily_task_hooks
from .giveaways import register_giveaways
from .lottery import register_lottery
from .fortune import register_fortune
from .nyan_takeover_group import register_nyan_takeover_group
from .nyan_takeover import register_nyan_takeover
from .nyan_takeover_auction import register_nyan_takeover_auction
from .nyan_takeover_drops import register_nyan_takeover_drops
from .halloween_2026 import register_halloween_2026
from .halloween_boot_choice_2026 import register_halloween_boot_choice_2026
from .nyan_archive_2026 import register_nyan_archive_2026
from .black_market import register_black_market
from .curator_recruitment import register_curator_recruitment
from .appeals import register_appeals
from .nyanik_skins_shop import register_nyanik_skins_shop
from .transfers import register_transfers
from .antifraud import register_antifraud
from .recent_transfers_20261011 import print_recent_wallet_transfers_20261011
from .broadcast import register_broadcast
from .nyan_confessions import register_nyan_confessions
from .maintenance import register_maintenance
from .wallet_survey import register_wallet_survey
from .nyan_future_vote import register_nyan_future_vote
from .nyan_awards_2026 import register_nyan_awards_2026
from .nyan_lavka import register_nyan_lavka
from .nyan_spy import register_nyan_spy
from .nyan_story_signup import register_nyan_story_signup
from .nyan_quest_signup import register_nyan_quest_signup
from .nyan_mafia import register_nyan_mafia
from .suggestions import register_suggestions
from .interactive_ideas import register_interactive_ideas
from .interactive_builder import register_interactive_builder
from .profile_overview import register_profile_overview
from .finance_analytics import register_finance_analytics
from .finance_recruitment import register_finance_recruitment
from .finance_stage2 import register_finance_stage2
from .finance_workspace import register_finance_workspace
from .elections import register_elections
from .elections_voting import register_elections_voting
from .bot_menu import sync_bot_menu_buttons
from .user_bans import register_user_bans
from .promo_delayed_fee import register_promo_delayed_fee
from .manual_grants_20261004 import apply_interactive_grants_20261004
from .manual_grants_20261004_backfill import backfill_interactive_grants_20261004
from .manual_request_35_animated_bg import apply_request_35_animated_profile_background
from .apology_promo_20261009 import ensure_apology_promo_20261009
from .verify_request35_bg import verify_request35_background
from .catalog_reprice_20261007 import apply_catalog_reprice_20261007
from .nyan_market_leftover_exchange_20261011 import apply_nyan_market_leftover_exchange_20261011
from .survey_channel_followups_20261011 import send_survey_channel_followups_20261011
from .last_message import register_last_message
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        backend_app.Base.metadata.create_all(backend_app.engine)
else:
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        register_campaign_promos()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        apply_interactive_grants_20261004()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        backfill_interactive_grants_20261004()
    register_limited_promos(backend_app.app)
    register_root_health(backend_app.app)
    register_extended_features(backend_app.app)
    register_promo_notify(backend_app.app)
    register_instant_notifications()
    register_advanced_features(backend_app.app)
    register_vip(backend_app.app)
    register_telegram_relay(backend_app.app)
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        apply_request_35_animated_profile_background()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        ensure_apology_promo_20261009()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        verify_request35_background()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        apply_catalog_reprice_20261007()
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        apply_nyan_market_leftover_exchange_20261011()
    register_referral_fix(backend_app.app)
    register_release_hardening(backend_app.app)
    register_achievements(backend_app.app)
    register_nyan_experience(backend_app.app)
    register_nyan_id(backend_app.app)
    register_activity(backend_app.app)
    register_daily_tasks(backend_app.app)
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        register_daily_tasks_defaults_v2()
    register_daily_task_hooks()
    register_giveaways(backend_app.app)
    register_lottery(backend_app.app)
    register_fortune(backend_app.app)
    register_nyan_takeover_group(backend_app.app)
    register_nyan_takeover(backend_app.app)
    register_nyan_takeover_auction(backend_app.app)
    register_nyan_takeover_drops(backend_app.app)
    register_halloween_2026(backend_app.app)
    register_halloween_boot_choice_2026(backend_app.app)
    register_nyan_archive_2026(backend_app.app)
    register_black_market(backend_app.app)
    register_curator_recruitment(backend_app.app)
    register_appeals(backend_app.app)
    register_nyanik_skins_shop(backend_app.app)
    register_transfers(backend_app.app)
    register_antifraud(backend_app.app)
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        print_recent_wallet_transfers_20261011()
    register_broadcast(backend_app.app)
    register_nyan_confessions(backend_app.app)
    register_maintenance(backend_app.app)
    register_quote_reflection(backend_app.app)
    register_nyan_future_vote(backend_app.app)
    register_nyan_awards_2026(backend_app.app)
    register_nyan_lavka(backend_app.app)
    register_nyan_spy(backend_app.app)
    register_nyan_story_signup(backend_app.app)
    register_nyan_quest_signup(backend_app.app)
    register_nyan_mafia(backend_app.app)
    register_wallet_survey(backend_app.app)
    register_suggestions(backend_app.app)
    register_interactive_ideas(backend_app.app)
    register_interactive_builder(backend_app.app)
    register_profile_overview(backend_app.app)
    register_finance_analytics(backend_app.app)
    register_finance_recruitment(backend_app.app)
    register_finance_stage2(backend_app.app)
    register_finance_workspace(backend_app.app)
    register_elections(backend_app.app)
    register_elections_voting(backend_app.app)
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        send_survey_channel_followups_20261011()
    register_user_bans(backend_app.app)
    register_promo_delayed_fee(backend_app.app)
    register_last_message(backend_app.app)
    if os.getenv('NYAN_SKIP_LEGACY_STARTUP_TASKS') != '1':
        sync_bot_menu_buttons()
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') != '1':
    from .nyan_world import register_world
    register_world(backend_app.app)
from .wallet_tools import register_wallet_tools, m as wallet_tools_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        wallet_tools_metadata.create_all(backend_app.engine)
else:
    register_wallet_tools(backend_app.app)
from .world_hub import register_world_hub, m as world_hub_metadata
from .prize_gifts import register_prize_gifts, m as prize_gifts_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        world_hub_metadata.create_all(backend_app.engine)
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        prize_gifts_metadata.create_all(backend_app.engine)
else:
    register_world_hub(backend_app.app)
    register_prize_gifts(backend_app.app)
from .wallet_plus import register_wallet_plus, m as wallet_plus_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        wallet_plus_metadata.create_all(backend_app.engine)
else:
    register_wallet_plus(backend_app.app)
from .world_news import register_world_news, m as world_news_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        world_news_metadata.create_all(backend_app.engine)
else:
    register_world_news(backend_app.app)
from .world_intro import register_world_intro, m as world_intro_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    if os.getenv('NYAN_MIGRATION_STAGING') != '1':
        world_intro_metadata.create_all(backend_app.engine)
else:
    register_world_intro(backend_app.app)
