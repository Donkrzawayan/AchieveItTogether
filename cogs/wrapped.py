import itertools
import logging
from collections import defaultdict
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from database.base import async_session_factory
from database.models import Goal, Progress
from database.repository import GoalRepository
from utils.i18n import get_text


class Wrapped(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logger = logging.getLogger(__name__)

    def _format(self, number: int) -> str:
        return f"{number:,}".replace(",", "\xa0")

    def _calculate_stats(self, all_entries: list[Progress], target_user_id: int) -> dict | None:
        user_totals: dict[int, int] = defaultdict(int)
        user_entries: list[Progress] = []

        for entry in all_entries:
            user_totals[entry.user_id] += entry.amount
            if entry.user_id == target_user_id:
                user_entries.append(entry)

        if not user_entries:
            return None

        server_total = sum(user_totals.values())
        user_total = user_totals[target_user_id]
        share_pct = (user_total / server_total * 100) if server_total > 0 else 0.0

        sorted_users = sorted(user_totals.items(), key=lambda x: x[1], reverse=True)
        rank = next((idx + 1 for idx, (uid, _) in enumerate(sorted_users) if uid == target_user_id), 1)
        total_participants = len(sorted_users)

        daily_totals: dict = defaultdict(int)
        monthly_totals: dict[int, int] = defaultdict(int)

        for entry in user_entries:
            ts = entry.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            else:
                ts = ts.astimezone(UTC)

            daily_totals[ts.date()] += entry.amount
            monthly_totals[ts.month] += entry.amount

        active_days = len(daily_totals)
        entry_count = len(user_entries)
        avg_per_day = round(user_total / active_days) if active_days > 0 else 0

        best_day, best_day_total = max(daily_totals.items(), key=lambda x: x[1])
        best_month_num, best_month_total = max(monthly_totals.items(), key=lambda x: x[1])

        sorted_days = sorted(daily_totals.keys())
        longest_streak = 1
        current_streak = 1
        for prev_day, curr_day in itertools.pairwise(sorted_days):
            if (curr_day - prev_day).days == 1:
                current_streak += 1
                longest_streak = max(longest_streak, current_streak)
            else:
                current_streak = 1

        return {
            "user_total": user_total,
            "server_total": server_total,
            "share_pct": share_pct,
            "rank": rank,
            "total_participants": total_participants,
            "active_days": active_days,
            "entry_count": entry_count,
            "avg_per_day": avg_per_day,
            "best_day": best_day,
            "best_day_total": best_day_total,
            "best_month_num": best_month_num,
            "best_month_total": best_month_total,
            "longest_streak": longest_streak,
        }

    def _get_rank_color(self, rank: int) -> discord.Color:
        podium_colors = {
            1: discord.Color.gold(),
            2: discord.Color(0xC0C0C0),  # 2. silver (#C0C0C0)
            3: discord.Color(0xCD7F32),  # 3. bronze (#CD7F32)
        }
        return podium_colors.get(rank, discord.Color.blue())

    def _build_wrapped_embed(
        self,
        locale: discord.Locale | None,
        target_user: discord.Member | discord.User,
        goal: Goal,
        year: int,
        stats: dict,
        all_time_total: int,
    ) -> discord.Embed:
        best_month_name = get_text(locale, f"wrapped.months.{stats['best_month_num']}")
        best_day_str = stats["best_day"].strftime("%d.%m.%Y")

        embed = discord.Embed(
            title=get_text(locale, "wrapped.title", year=year, goal=goal.name),
            description=get_text(locale, "wrapped.description", user=target_user.mention, goal=goal.name, year=year),
            color=self._get_rank_color(stats["rank"]),
        )
        embed.set_author(name=target_user.display_name, icon_url=target_user.display_avatar.url)
        embed.set_thumbnail(url=target_user.display_avatar.url)

        total_val = f"**{self._format(stats['user_total'])}**"
        if all_time_total > stats["user_total"]:
            total_val += "\n" + get_text(locale, "wrapped.all_time_sub", total=self._format(all_time_total))

        embed.add_field(
            name=get_text(locale, "wrapped.field_total", year=year),
            value=total_val,
            inline=True,
        )
        embed.add_field(
            name=get_text(locale, "wrapped.field_rank"),
            value=get_text(
                locale,
                "wrapped.field_rank_val",
                rank=stats["rank"],
                participants=stats["total_participants"],
                share=f"{stats['share_pct']:.1f}",
            ),
            inline=True,
        )
        embed.add_field(
            name=get_text(locale, "wrapped.field_streak"),
            value=get_text(locale, "wrapped.field_streak_val", days=stats["longest_streak"]),
            inline=True,
        )
        embed.add_field(
            name=get_text(locale, "wrapped.field_activity"),
            value=get_text(
                locale,
                "wrapped.field_activity_val",
                days=stats["active_days"],
                entries=stats["entry_count"],
                avg=self._format(stats["avg_per_day"]),
            ),
            inline=True,
        )
        embed.add_field(
            name=get_text(locale, "wrapped.field_best_month"),
            value=get_text(
                locale,
                "wrapped.field_best_month_val",
                month=best_month_name,
                total=self._format(stats["best_month_total"]),
            ),
            inline=True,
        )
        embed.add_field(
            name=get_text(locale, "wrapped.field_best_day"),
            value=get_text(
                locale,
                "wrapped.field_best_day_val",
                total=self._format(stats["best_day_total"]),
                date=best_day_str,
            ),
            inline=True,
        )

        embed.set_footer(text=get_text(locale, "wrapped.footer", year=year))
        return embed

    async def goal_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if not interaction.guild_id:
            return []
        async with async_session_factory() as session:
            repo = GoalRepository(session)
            goals = await repo.get_available_goals_for_channel(interaction.guild_id, interaction.channel_id)

        query = current.lower().strip()
        return [app_commands.Choice(name=g.name, value=g.name) for g in goals if query in g.name.lower()][:25]

    @app_commands.command(name="wrapped", description="Show a yearly summary for a goal.")
    @app_commands.describe(goal="Goal name (optional if a goal is assigned to this channel)")
    @app_commands.autocomplete(goal=goal_autocomplete)
    @app_commands.guild_only()
    async def wrapped(
        self,
        interaction: discord.Interaction,
        goal: str | None = None,
    ):
        locale = interaction.locale
        target_user = interaction.user
        current_year = datetime.now(UTC).year

        self.logger.info(f"/wrapped called by {interaction.user.name} on goal '{goal}'")

        async with async_session_factory() as session:
            repo = GoalRepository(session)

            if goal:
                goal_name_clean = goal.lower().strip()
                resolved_goal = await repo.get_goal_by_name(interaction.guild_id, goal_name_clean)
                if not resolved_goal:
                    await interaction.response.send_message(
                        get_text(locale, "wrapped.not_found", goal=goal_name_clean),
                        ephemeral=True,
                    )
                    return
                if resolved_goal.channel_id is not None and resolved_goal.channel_id != interaction.channel_id:
                    await interaction.response.send_message(
                        get_text(
                            locale, "wrapped.wrong_channel", goal=resolved_goal.name, channel=resolved_goal.channel_id
                        ),
                        ephemeral=True,
                    )
                    return
            else:
                channel_goals = await repo.get_goals_by_channel(interaction.guild_id, interaction.channel_id)
                if not channel_goals:
                    await interaction.response.send_message(
                        get_text(locale, "wrapped.no_channel_goal"),
                        ephemeral=True,
                    )
                    return
                if len(channel_goals) > 1:
                    names = ", ".join(f"**{g.name}**" for g in channel_goals)
                    await interaction.response.send_message(
                        get_text(locale, "wrapped.multiple_channel_goals", goals=names),
                        ephemeral=True,
                    )
                    return
                resolved_goal = channel_goals[0]

            all_entries = list(await repo.get_goal_progress_for_year(resolved_goal.id, current_year))
            all_time_total = await repo.get_user_progress(resolved_goal.id, target_user.id)

        stats = self._calculate_stats(all_entries, target_user.id)
        if not stats:
            await interaction.response.send_message(
                get_text(
                    locale,
                    "wrapped.no_progress",
                    user=target_user.mention,
                    goal=resolved_goal.name,
                    year=current_year,
                ),
                ephemeral=False,
            )
            return

        embed = self._build_wrapped_embed(
            locale=locale,
            target_user=target_user,
            goal=resolved_goal,
            year=current_year,
            stats=stats,
            all_time_total=all_time_total,
        )
        await interaction.response.send_message(embed=embed, ephemeral=False)


async def setup(bot):
    await bot.add_cog(Wrapped(bot))
