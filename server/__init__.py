import os

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL отсутствует: Nyan Wallet не запускается без постоянной PostgreSQL базы")

if not DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
    raise RuntimeError("DATABASE_URL должен указывать на PostgreSQL")

from . import backend_app as backend_app
from .quote_reflection import register_quote_reflection
from .root_health import register_root_health
from .extended_features import register_extended_features
from .promo_notify import register_promo_notify
from .campaign_promos import register_campaign_promos
from .limited_promos import register_limited_promos
from .instant_notifications import register_instant_notifications
from .telegram_relay import register_telegram_relay
from .advanced_features import register_advanced_features
from .vip import register_vip
from .vip_plus import register_vip_plus
from .referral_fix import register_referral_fix
from .release_hardening import register_release_hardening
from .achievements import register_achievements
from .nyan_id import register_nyan_id
from .nyan_experience import register_nyan_experience
from .activity import register_activity
from .daily_tasks import register_daily_tasks
from .daily_v3 import register_daily_v3
from .daily_tasks_defaults_v2 import register_daily_tasks_defaults_v2
from .daily_task_hooks import register_daily_task_hooks
from .giveaways import register_giveaways
from .appeals import register_appeals
from .nyanik_skins_shop import register_nyanik_skins_shop
from .transfers import register_transfers
from .antifraud import register_antifraud
from .recent_transfers_20261011 import print_recent_wallet_transfers_20261011
from .broadcast import register_broadcast
from .maintenance import register_maintenance
from .wallet_survey import register_wallet_survey
from .nyan_future_vote import register_nyan_future_vote
from .nyan_spy import register_nyan_spy
from .nyan_story_signup import register_nyan_story_signup
from .nyan_quest_signup import register_nyan_quest_signup
from .suggestions import register_suggestions
from .interactive_ideas import register_interactive_ideas
from .interactive_builder import register_interactive_builder
from .profile_overview import register_profile_overview
from .finance_analytics import register_finance_analytics
from .lottery import register_lottery
from .fortune import register_fortune
from .nyan_takeover_group import register_nyan_takeover_group
from .nyan_takeover import register_nyan_takeover
from .nyan_takeover_auction import register_nyan_takeover_auction
from .nyan_takeover_drops import register_nyan_takeover_drops
from .halloween_2026 import register_halloween_2026
from .halloween_boot_choice_2026 import register_halloween_boot_choice_2026
from .curator_recruitment import register_curator_recruitment
from .finance_recruitment import register_finance_recruitment
from .finance_stage2 import register_finance_stage2
from .finance_workspace import register_finance_workspace
from .elections import register_elections
from .elections_voting import register_elections_voting
from .bot_menu import sync_bot_menu_buttons
from .nyan_world import register_world, m as world_metadata
from .user_bans import register_user_bans
from .nyan_lavka import register_nyan_lavka
from .promo_delayed_fee import register_promo_delayed_fee
from .manual_grants_20261004 import apply_interactive_grants_20261004
from .manual_grants_20261004_backfill import backfill_interactive_grants_20261004
from .manual_request_35_animated_bg import apply_request_35_animated_profile_background
from .apology_promo_20261009 import ensure_apology_promo_20261009
from .verify_request35_bg import verify_request35_background
from .catalog_reprice_20261007 import apply_catalog_reprice_20261007
from .nyan_market_leftover_exchange_20261011 import apply_nyan_market_leftover_exchange_20261011
from .survey_channel_followups_20261011 import send_survey_channel_followups_20261011

# Restore-time schema build: register all ORM models without running grants,
# Telegram calls, notification workers or other startup side effects.
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    backend_app.Base.metadata.create_all(backend_app.engine)
    world_metadata.create_all(backend_app.engine)
else:
    register_campaign_promos()
    apply_interactive_grants_20261004()
    backfill_interactive_grants_20261004()
    register_limited_promos(backend_app.app)
    register_root_health(backend_app.app)
    register_extended_features(backend_app.app)
    register_promo_notify(backend_app.app)
    register_instant_notifications()
    register_advanced_features(backend_app.app)
    pass  # VIP retired
    pass  # VIP retired
    register_telegram_relay(backend_app.app)
    apply_request_35_animated_profile_background()
    ensure_apology_promo_20261009()
    verify_request35_background()
    apply_catalog_reprice_20261007()
    apply_nyan_market_leftover_exchange_20261011()
    register_referral_fix(backend_app.app)
    register_release_hardening(backend_app.app)
    register_achievements(backend_app.app)
    register_nyan_experience(backend_app.app)
    register_nyan_id(backend_app.app)
    register_activity(backend_app.app)
    register_daily_v3(backend_app.app)
    pass  # Daily v3
    pass  # Daily v3
    register_giveaways(backend_app.app)
    register_appeals(backend_app.app)
    register_nyanik_skins_shop(backend_app.app)
    register_transfers(backend_app.app)
    register_antifraud(backend_app.app)
    print_recent_wallet_transfers_20261011()
    pass  # NYAN WORLD moved to its independent service
    register_broadcast(backend_app.app)
    register_maintenance(backend_app.app)
    register_quote_reflection(backend_app.app)
    register_nyan_future_vote(backend_app.app)
    register_nyan_spy(backend_app.app)
    register_nyan_story_signup(backend_app.app)
    register_nyan_quest_signup(backend_app.app)
    register_suggestions(backend_app.app)
    pass  # retired interactive_ideas
    pass  # retired interactive_builder
    register_profile_overview(backend_app.app)
    register_finance_analytics(backend_app.app)
    pass  # retired lottery
    pass  # retired fortune
    register_nyan_takeover_group(backend_app.app)
    register_nyan_takeover(backend_app.app)
    register_nyan_takeover_auction(backend_app.app)
    register_nyan_takeover_drops(backend_app.app)
    register_halloween_2026(backend_app.app)
    register_halloween_boot_choice_2026(backend_app.app)
    register_curator_recruitment(backend_app.app)
    # 2026-10-19: Elections, the old wallet survey and financial-admin
    # recruitment are retired. Keep ORM module imports above for safe schema
    # restoration and keep finance_workspace for active trainees/requests.
    register_finance_workspace(backend_app.app)
    register_user_bans(backend_app.app)
    register_nyan_lavka(backend_app.app)
    register_promo_delayed_fee(backend_app.app)
    sync_bot_menu_buttons()
    

# WALLET_TOOLS_V1
from .wallet_tools import register_wallet_tools, m as wallet_tools_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    wallet_tools_metadata.create_all(backend_app.engine)
else:
    register_wallet_tools(backend_app.app)

# WORLD_HUB_V1
from .world_hub import register_world_hub, m as world_hub_metadata
from .prize_gifts import register_prize_gifts, m as prize_gifts_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    world_hub_metadata.create_all(backend_app.engine)
    prize_gifts_metadata.create_all(backend_app.engine)
else:
    pass  # NYAN WORLD moved to its independent service
    register_prize_gifts(backend_app.app)

# WALLET_PLUS_V1
from .wallet_plus import register_wallet_plus, m as wallet_plus_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    wallet_plus_metadata.create_all(backend_app.engine)
else:
    register_wallet_plus(backend_app.app)


# WORLD_NEWS_EDITOR_V1
from .world_news import register_world_news, m as world_news_metadata
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    world_news_metadata.create_all(backend_app.engine)
else:
    pass  # NYAN WORLD moved to its independent service
# WORLD_INTRO_V1
from .world_intro import register_world_intro, m as world_intro_metadata
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    world_intro_metadata.create_all(backend_app.engine)
else:
    pass  # NYAN WORLD moved to its independent service

# LAST_DAY_V1
from .last_day import register_last_day, m as last_day_metadata
if os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':
    last_day_metadata.create_all(backend_app.engine)
else:
    register_last_day(backend_app.app)

# NYAN_FINAL_LAVKA_V1
from .final_lavka import register_final_lavka as _register_final_lavka
if __import__("os").environ.get("NYAN_RESTORE_SCHEMA_ONLY") != "1":
    _register_final_lavka(backend_app.app)

# NYAN_COLLECTIBLES_BETA_V1
from .nyan_collectibles import register_collectibles as _register_collectibles
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    backend_app.Base.metadata.create_all(backend_app.engine)
else:
    _register_collectibles(backend_app.app)
