"""Story, characters, locations, world, screenplay hierarchy services."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Act,
    Character,
    CharacterReference,
    CharacterRelationship,
    Dialogue,
    Episode,
    Location,
    Scene,
    Season,
    Shot,
    Story,
    StoryFact,
    StoryVersion,
    TimelineEvent,
    User,
    WorldEntity,
)
from app.rag.service import RagService
from app.services.events import EventBus
from app.services.project_service import ProjectService


class StoryService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)

    async def get_or_create_main_story(self, owner: User, project_id: str) -> Story:
        project = await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Story).where(Story.project_id == project.id, Story.is_main.is_(True)).limit(1)
        )
        story = result.scalar_one_or_none()
        if story:
            return story
        story = Story(
            project_id=project.id,
            title="Main Story",
            is_main=True,
            idea=project.premise or project.logline,
            premise=project.premise,
            logline=project.logline,
            synopsis=project.synopsis,
            genre=project.genre,
            theme=project.theme,
            tone=project.tone,
            audience=project.audience,
            conflict=project.conflict,
            stakes=project.stakes,
            bible={"characters": [], "locations": [], "rules": [], "tone": project.tone},
        )
        self.db.add(story)
        await self.db.commit()
        await self.db.refresh(story)
        return story

    async def update_story(self, owner: User, project_id: str, data: dict[str, Any]) -> Story:
        story = await self.get_or_create_main_story(owner, project_id)
        allowed = {
            "title",
            "idea",
            "premise",
            "logline",
            "synopsis",
            "genre",
            "theme",
            "tone",
            "audience",
            "conflict",
            "stakes",
            "structure",
            "plot",
            "character_arcs",
            "ending",
            "bible",
        }
        for key, value in data.items():
            if key in allowed:
                setattr(story, key, value)
        await self.db.commit()
        await self.db.refresh(story)
        await self.events.emit("STORY_UPDATED", project_id=project_id, payload={"story_id": story.id})
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Story update: {story.title}\n{story.logline or ''}\n{story.synopsis or ''}",
            asset_type="story",
            metadata={"story_id": story.id, "status": "CANON"},
        )
        return story

    async def create_branch(
        self, owner: User, project_id: str, label: str, branch_name: str
    ) -> StoryVersion:
        story = await self.get_or_create_main_story(owner, project_id)
        snapshot = {
            "title": story.title,
            "idea": story.idea,
            "premise": story.premise,
            "logline": story.logline,
            "synopsis": story.synopsis,
            "genre": story.genre,
            "theme": story.theme,
            "tone": story.tone,
            "ending": story.ending,
            "plot": story.plot,
            "structure": story.structure,
            "bible": story.bible,
        }
        version = StoryVersion(
            story_id=story.id,
            label=label,
            branch_name=branch_name,
            snapshot=snapshot,
            is_active=False,
        )
        self.db.add(version)
        await self.db.commit()
        await self.db.refresh(version)
        return version

    async def list_versions(self, owner: User, project_id: str) -> list[StoryVersion]:
        story = await self.get_or_create_main_story(owner, project_id)
        result = await self.db.execute(
            select(StoryVersion).where(StoryVersion.story_id == story.id).order_by(StoryVersion.created_at.desc())
        )
        return list(result.scalars().all())

    async def restore_version(self, owner: User, project_id: str, version_id: str):
        story = await self.get_or_create_main_story(owner, project_id)
        result = await self.db.execute(
            select(StoryVersion).where(StoryVersion.id == version_id, StoryVersion.story_id == story.id)
        )
        version = result.scalar_one_or_none()
        if not version:
            raise HTTPException(status_code=404, detail="Story version not found")
        snap = version.snapshot or {}
        for key in (
            "title",
            "idea",
            "premise",
            "logline",
            "synopsis",
            "genre",
            "theme",
            "tone",
            "ending",
            "plot",
            "structure",
            "bible",
        ):
            if key in snap:
                setattr(story, key, snap[key])
        others = await self.db.execute(select(StoryVersion).where(StoryVersion.story_id == story.id))
        for row in others.scalars().all():
            row.is_active = row.id == version.id
        await self.db.commit()
        await self.db.refresh(story)
        return story

    async def add_fact(
        self, owner: User, project_id: str, key: str, value: str, status: str = "CANON", category: str | None = None
    ) -> StoryFact:
        story = await self.get_or_create_main_story(owner, project_id)
        fact = StoryFact(
            story_id=story.id,
            project_id=project_id,
            key=key,
            value=value,
            status=status,
            category=category,
        )
        self.db.add(fact)
        await self.db.commit()
        await self.db.refresh(fact)
        if status == "CANON":
            await RagService(self.db).ingest(
                project_id=project_id,
                content=f"Fact [{key}]: {value}",
                asset_type="fact",
                metadata={"fact_id": fact.id, "status": status},
            )
        return fact

    async def list_facts(self, owner: User, project_id: str) -> list[StoryFact]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(StoryFact).where(StoryFact.project_id == project_id).order_by(StoryFact.created_at.desc())
        )
        return list(result.scalars().all())


class CharacterService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)

    async def create(self, owner: User, project_id: str, data: dict[str, Any]) -> Character:
        await self.projects.get_owned(owner, project_id)
        character = Character(project_id=project_id, **_pick(data, Character))
        self.db.add(character)
        await self.db.commit()
        await self.db.refresh(character)
        await self.events.emit(
            "CHARACTER_CREATED", project_id=project_id, payload={"character_id": character.id, "name": character.name}
        )
        await RagService(self.db).ingest(
            project_id=project_id,
            content=_character_text(character),
            asset_type="character",
            memory_status="CANON",
            metadata={"character_id": character.id, "status": "CANON"},
        )
        return await self.get(owner, project_id, character.id)

    async def list(self, owner: User, project_id: str) -> list[Character]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Character)
            .where(Character.project_id == project_id)
            .options(selectinload(Character.references))
            .execution_options(populate_existing=True)
            .order_by(Character.created_at.asc())
        )
        return list(result.scalars().unique().all())

    async def get(self, owner: User, project_id: str, character_id: str) -> Character:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Character)
            .where(Character.id == character_id, Character.project_id == project_id)
            .options(selectinload(Character.references))
            .execution_options(populate_existing=True)
        )
        character = result.scalar_one_or_none()
        if not character:
            raise HTTPException(status_code=404, detail="Character not found")
        # Ensure relationship isn't a stale empty collection from earlier in the request
        await self.db.refresh(character, attribute_names=["references"])
        return character

    async def update(self, owner: User, project_id: str, character_id: str, data: dict[str, Any]) -> Character:
        character = await self.get(owner, project_id, character_id)
        for key, value in _pick(data, Character).items():
            setattr(character, key, value)
        await self.db.commit()
        return await self.get(owner, project_id, character_id)

    async def add_reference(
        self,
        owner: User,
        project_id: str,
        character_id: str,
        *,
        asset_id: Optional[str],
        url: Optional[str],
        prompt: Optional[str] = None,
        label: str = "candidate",
        media_kind: str = "IMAGE",
        source: str = "upload",
        select_as_primary: bool = False,
    ) -> CharacterReference:
        await self.get(owner, project_id, character_id)
        existing = await self.db.execute(
            select(CharacterReference).where(CharacterReference.character_id == character_id)
        )
        refs = list(existing.scalars().all())
        ref = CharacterReference(
            character_id=character_id,
            asset_id=asset_id,
            url=url,
            prompt=prompt,
            label=label,
            media_kind=media_kind.upper(),
            source=source,
            is_selected=False,
            version=len(refs) + 1,
        )
        self.db.add(ref)
        await self.db.commit()
        await self.db.refresh(ref)
        should_select = select_as_primary or not any(getattr(r, "is_selected", False) for r in refs)
        if should_select:
            await self.select_reference(owner, project_id, character_id, ref.id)
            await self.db.refresh(ref)
        return ref

    async def select_reference(
        self, owner: User, project_id: str, character_id: str, reference_id: str
    ) -> Character:
        await self.get(owner, project_id, character_id)
        result = await self.db.execute(
            select(CharacterReference).where(
                CharacterReference.id == reference_id,
                CharacterReference.character_id == character_id,
            )
        )
        chosen = result.scalar_one_or_none()
        if not chosen:
            raise HTTPException(status_code=404, detail="Reference not found")
        others = await self.db.execute(
            select(CharacterReference).where(CharacterReference.character_id == character_id)
        )
        for ref in others.scalars().all():
            ref.is_selected = ref.id == reference_id
            if ref.is_selected:
                ref.label = "selected"
            elif ref.label == "selected":
                ref.label = "candidate"
        await self.db.commit()
        await self.events.emit(
            "CHARACTER_LOOK_SELECTED",
            project_id=project_id,
            payload={"character_id": character_id, "reference_id": reference_id},
        )
        await RagService(self.db).ingest(
            project_id=project_id,
            content=(
                f"Canon look locked for character {character_id}: "
                f"{chosen.prompt or chosen.label or 'selected reference'}"
            ),
            asset_type="character",
            memory_status="CANON",
            metadata={"character_id": character_id, "reference_id": reference_id, "status": "CANON"},
        )
        return await self.get(owner, project_id, character_id)

    async def add_relationship(
        self,
        owner: User,
        project_id: str,
        from_id: str,
        to_id: str,
        relationship_type: str,
        notes: Optional[str] = None,
    ) -> CharacterRelationship:
        await self.get(owner, project_id, from_id)
        await self.get(owner, project_id, to_id)
        rel = CharacterRelationship(
            project_id=project_id,
            from_character_id=from_id,
            to_character_id=to_id,
            relationship_type=relationship_type,
            notes=notes,
        )
        self.db.add(rel)
        await self.db.commit()
        await self.db.refresh(rel)
        return rel


class LocationService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)

    async def create(self, owner: User, project_id: str, data: dict[str, Any]) -> Location:
        await self.projects.get_owned(owner, project_id)
        location = Location(project_id=project_id, **_pick(data, Location))
        self.db.add(location)
        await self.db.commit()
        await self.db.refresh(location)
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Location {location.name}: {location.description or ''}",
            asset_type="location",
            memory_status="CANON",
            metadata={"location_id": location.id, "status": "CANON"},
        )
        return location

    async def list(self, owner: User, project_id: str) -> list[Location]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Location).where(Location.project_id == project_id).order_by(Location.created_at.asc())
        )
        return list(result.scalars().all())


class WorldService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)

    async def create(self, owner: User, project_id: str, data: dict[str, Any]) -> WorldEntity:
        await self.projects.get_owned(owner, project_id)
        entity = WorldEntity(project_id=project_id, **_pick(data, WorldEntity))
        self.db.add(entity)
        await self.db.commit()
        await self.db.refresh(entity)
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"World {entity.kind} {entity.name}: {entity.description or ''}",
            asset_type="world",
            memory_status="CANON",
            metadata={"world_entity_id": entity.id, "status": "CANON"},
        )
        return entity

    async def list(self, owner: User, project_id: str) -> list[WorldEntity]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(WorldEntity).where(WorldEntity.project_id == project_id).order_by(WorldEntity.created_at.asc())
        )
        return list(result.scalars().all())


class ScreenplayService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)

    async def create_season(self, owner: User, project_id: str, number: int, title: str) -> Season:
        await self.projects.get_owned(owner, project_id)
        season = Season(project_id=project_id, number=number, title=title)
        self.db.add(season)
        await self.db.commit()
        await self.db.refresh(season)
        return season

    async def create_episode(
        self, owner: User, project_id: str, title: str, number: int = 1, season_id: Optional[str] = None, **extra
    ) -> Episode:
        await self.projects.get_owned(owner, project_id)
        episode = Episode(
            project_id=project_id,
            season_id=season_id,
            number=number,
            title=title,
            logline=extra.get("logline"),
            synopsis=extra.get("synopsis"),
        )
        self.db.add(episode)
        await self.db.commit()
        await self.db.refresh(episode)
        return episode

    async def create_act(
        self, owner: User, project_id: str, title: str, number: int = 1, episode_id: Optional[str] = None, summary: Optional[str] = None
    ) -> Act:
        await self.projects.get_owned(owner, project_id)
        act = Act(project_id=project_id, episode_id=episode_id, number=number, title=title, summary=summary)
        self.db.add(act)
        await self.db.commit()
        await self.db.refresh(act)
        return act

    async def create_scene(self, owner: User, project_id: str, data: dict[str, Any]) -> Scene:
        await self.projects.get_owned(owner, project_id)
        scene = Scene(project_id=project_id, **_pick(data, Scene))
        self.db.add(scene)
        await self.db.commit()
        await self.db.refresh(scene)
        await self.events.emit("SCENE_CREATED", project_id=project_id, payload={"scene_id": scene.id})
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Scene {scene.title}: {scene.description or ''}",
            asset_type="scene",
            memory_status="CANON",
            metadata={"scene_id": scene.id, "status": "CANON"},
        )
        return scene

    async def list_scenes(self, owner: User, project_id: str) -> list[Scene]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Scene).where(Scene.project_id == project_id).order_by(Scene.sort_order.asc(), Scene.number.asc())
        )
        return list(result.scalars().all())

    async def create_dialogue(self, owner: User, project_id: str, scene_id: str, data: dict[str, Any]) -> Dialogue:
        await self.projects.get_owned(owner, project_id)
        dialogue = Dialogue(scene_id=scene_id, **_pick(data, Dialogue))
        self.db.add(dialogue)
        await self.db.commit()
        await self.db.refresh(dialogue)
        return dialogue

    async def create_shot(self, owner: User, project_id: str, data: dict[str, Any]) -> Shot:
        await self.projects.get_owned(owner, project_id)
        shot = Shot(project_id=project_id, **_pick(data, Shot))
        self.db.add(shot)
        await self.db.commit()
        await self.db.refresh(shot)
        await self.events.emit("SHOT_CREATED", project_id=project_id, payload={"shot_id": shot.id})
        return shot

    async def list_shots(self, owner: User, project_id: str, scene_id: Optional[str] = None) -> list[Shot]:
        await self.projects.get_owned(owner, project_id)
        q = select(Shot).where(Shot.project_id == project_id).order_by(Shot.sort_order.asc(), Shot.number.asc())
        if scene_id:
            q = q.where(Shot.scene_id == scene_id)
        result = await self.db.execute(q)
        return list(result.scalars().all())

    async def list_episodes(self, owner: User, project_id: str) -> list[Episode]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Episode).where(Episode.project_id == project_id).order_by(Episode.number.asc())
        )
        return list(result.scalars().all())


class ContinuityService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)

    async def add_event(self, owner: User, project_id: str, data: dict[str, Any]) -> TimelineEvent:
        await self.projects.get_owned(owner, project_id)
        event = TimelineEvent(project_id=project_id, **_pick(data, TimelineEvent))
        self.db.add(event)
        await self.db.commit()
        await self.db.refresh(event)
        return event

    async def list_events(self, owner: User, project_id: str) -> list[TimelineEvent]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(TimelineEvent)
            .where(TimelineEvent.project_id == project_id)
            .order_by(TimelineEvent.sort_order.asc(), TimelineEvent.created_at.asc())
        )
        return list(result.scalars().all())


def _pick(data: dict[str, Any], model) -> dict[str, Any]:
    cols = {c.name for c in model.__table__.columns} - {"id", "created_at", "updated_at", "project_id"}
    # map metadata -> metadata_json
    out = {}
    for key, value in data.items():
        if key == "metadata":
            out["metadata_json"] = value
        elif key in cols:
            out[key] = value
    return out


def _character_text(c: Character) -> str:
    parts = [
        f"Character: {c.name}",
        f"Age: {c.age}" if c.age else None,
        f"Personality: {c.personality}" if c.personality else None,
        f"Background: {c.background}" if c.background else None,
        f"Motivation: {c.motivation}" if c.motivation else None,
        f"Goal: {c.goal}" if c.goal else None,
        f"Fear: {c.fear}" if c.fear else None,
        f"Appearance: {c.appearance}" if c.appearance else None,
        f"Arc: {c.arc}" if c.arc else None,
    ]
    return "\n".join(p for p in parts if p)
