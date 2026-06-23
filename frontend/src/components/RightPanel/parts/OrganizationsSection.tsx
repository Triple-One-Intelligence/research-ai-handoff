// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { PAGE_SIZE } from "../constants";
import type {
  EntitySuggestion,
  NameSort,
  OrganizationRef,
  SectionCount,
  SectionState,
} from "../../../types/types";
import { IconOrganization } from "../../../assets/icons";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import { SelectControl } from "../../common/SelectControl";
import CollapsibleCard from "../CollapsibleCard";
import { ConnectionListLoadMoreSkeleton } from "./ConnectionListSkeleton";

// Name plus context: where the unit sits (PART_OF chain to the university) for
// internal orgs, country for external ones, and a "current" badge when the
// affiliation period is active. Shows what the org *is*, not just its name.
// ROR org types are lowercase codes that need a readable (translated) label;
// Pure types ("Faculties / Services") are already display text and pass through.
const ROR_ORG_TYPES = new Set([
  "education", "healthcare", "company", "archive", "nonprofit",
  "government", "facility", "funder", "other",
]);

function OrgItemBody({ org }: { org: OrganizationRef }) {
  const { t } = useTranslation();
  // Reads as "what it is · where it sits": e.g.
  // "Educational institution · part of Faculteit REBO › Universiteit Utrecht".
  const metaParts: string[] = [];
  // Pure stores literal "Undefined" for unclassified units; showing that as the
  // type is noise, not information.
  if (org.org_type && org.org_type.toLowerCase() !== "undefined") {
    metaParts.push(
      ROR_ORG_TYPES.has(org.org_type) ? t(`rightPanel.orgTypes.${org.org_type}`) : org.org_type,
    );
  }
  // Sub-units sit inside the org being viewed by definition, so their "part of"
  // chain would repeat the current page on every row — the group heading already
  // says it once. Parents/partners keep the chain (it shows *their* context),
  // but deep Pure trees collapse to "immediate parent › … › institution" —
  // the middle of a seven-level chain is noise at this size.
  let chainText: string | null = null;
  let chainFull: string | null = null;
  if (org.parents && org.parents.length > 0 && org.relation !== "subunit") {
    const collapsed = org.parents.length > 3;
    const chain = collapsed
      ? [org.parents[0], "…", org.parents[org.parents.length - 1]]
      : org.parents;
    chainText = t("rightPanel.partOfChain", { chain: chain.join(" › ") });
    // Collapsed chains expand in place on hover (CSS swap) — instant and
    // visible, unlike the native title tooltip with its hover delay.
    if (collapsed) {
      chainFull = t("rightPanel.partOfChain", { chain: org.parents.join(" › ") });
    }
  } else if (org.country) {
    chainText = org.country;
  }
  const typeText = metaParts.join(" · ");
  return (
    <span className="connection-item-text">
      <ExpandableTruncatedText
        text={org.name}
        lines={2}
        expandLabel={t("rightPanel.showFullName")}
        collapseLabel={t("rightPanel.hideFullName")}
      />
      {(typeText || chainText || org.is_current) && (
        <span className="connection-item-meta">
          {org.is_current && (
            <span className="org-current-badge">{t("rightPanel.currentAffiliation")}</span>
          )}
          {typeText}
          {typeText && chainText ? " · " : ""}
          {chainText && (
            <span className={chainFull ? "org-part-of-chain org-part-of-chain--expandable" : "org-part-of-chain"}>
              <span className="org-part-of-chain__short">{chainText}</span>
              {chainFull && <span className="org-part-of-chain__full">{chainFull}</span>}
            </span>
          )}
        </span>
      )}
    </span>
  );
}

function OrgItem({
  org,
  onSelectEntity,
}: {
  org: OrganizationRef;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
}) {
  const { t } = useTranslation();
  const isExternal = org.is_internal === false;

  // External orgs are clickable too — the new database carries their members,
  // outputs and PART_OF lineage — they are only excluded from the search bar.
  return (
    <Link
      className={isExternal ? "connection-item organization clickable external" : "connection-item organization clickable"}
      title={isExternal ? t("rightPanel.externalOrgTooltip") : undefined}
      to={`/organization/${org.organization_id}`}
      onClick={(e) =>
        onSelectEntity(e, {
          id: org.organization_id,
          type: "organization",
          label: org.name,
        })
      }
    >
      <span className="entity-type-badge organization" aria-hidden>
        <IconOrganization />
      </span>
      <OrgItemBody org={org} />
    </Link>
  );
}

const RELATION_GROUP_KEY: Record<string, string> = {
  parent: "rightPanel.parentOrgsGroup",
  subunit: "rightPanel.subOrgsGroup",
  partner: "rightPanel.partnerOrgsGroup",
};

// Org-page lists arrive ordered parents -> sub-units -> partners (server-side
// relation rank), so one pass inserts a small heading at each relation change.
// Person-page affiliations carry no relation and render as a plain list.
function OrgList({
  orgs,
  onSelectEntity,
}: {
  orgs: OrganizationRef[];
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
}) {
  const { t } = useTranslation();

  // Consecutive runs of the same relation become one boxed group (the server
  // orders parents -> sub-units -> partners, so each relation appears once).
  const groups: { relation: string | null; orgs: OrganizationRef[] }[] = [];
  orgs.forEach((org) => {
    const relation = org.relation ?? null;
    const last = groups[groups.length - 1];
    if (last && last.relation === relation) {
      last.orgs.push(org);
    } else {
      groups.push({ relation, orgs: [org] });
    }
  });

  const itemsOf = (group: OrganizationRef[]) =>
    group.map((org) => (
      <li key={org.organization_id}>
        <OrgItem org={org} onSelectEntity={onSelectEntity} />
      </li>
    ));

  // Person-page affiliations carry no relation: plain flat list, no boxes.
  if (groups.every((g) => g.relation === null)) {
    return <ul className="connection-list">{itemsOf(orgs)}</ul>;
  }

  return (
    <div className="org-relation-groups">
      {groups.map((group) => (
        <section
          key={group.relation ?? "none"}
          className={`org-relation-group org-relation-group--${group.relation ?? "none"}`}
        >
          {group.relation && (
            <p className={`org-relation-group-label org-relation-group-label--${group.relation}`}>
              {t(RELATION_GROUP_KEY[group.relation])}
            </p>
          )}
          <ul className="connection-list">{itemsOf(group.orgs)}</ul>
        </section>
      ))}
    </div>
  );
}

interface OrganizationsSectionProps {
  organizations: OrganizationRef[];
  pagination: SectionState;
  totalCountAuthoritative?: SectionCount | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  organizationsNameSort: NameSort;
  onOrganizationsNameSortChange: (sort: NameSort) => void;
  nameFilter: string;
  onNameFilterChange: (value: string) => void;
  filterPending?: boolean;
  onLoadMore: () => Promise<void>;
  /** Per-group pagination: each half (internal/external) pages independently. */
  internalHasMore?: boolean;
  externalHasMore?: boolean;
  onLoadMoreGroup?: (group: "internal" | "external") => Promise<void>;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
  loadMoreRowRef: RefObject<HTMLDivElement | null>;
}

function OrganizationsSection({
  organizations,
  pagination,
  totalCountAuthoritative,
  open,
  onOpenChange,
  organizationsNameSort,
  onOrganizationsNameSortChange,
  nameFilter,
  onNameFilterChange,
  filterPending,
  onLoadMore,
  internalHasMore: internalServerHasMore,
  externalHasMore: externalServerHasMore,
  onLoadMoreGroup,
  onSelectEntity,
  loadMoreRowRef,
}: OrganizationsSectionProps) {
  const { t } = useTranslation();

  const [internalShown, setInternalShown] = useState(PAGE_SIZE);
  const [externalShown, setExternalShown] = useState(PAGE_SIZE);

  // Reset shown counts when the parent switches entities (organizations goes 0 → >0).
  const prevLengthRef = useRef(0);
  useEffect(() => {
    if (organizations.length > 0 && prevLengthRef.current === 0) {
      setInternalShown(PAGE_SIZE);
      setExternalShown(PAGE_SIZE);
    }
    prevLengthRef.current = organizations.length;
  }, [organizations.length]);

  const allInternalOrgs = organizations.filter((o) => o.is_internal !== false);
  const allExternalOrgs = organizations.filter((o) => o.is_internal === false);
  const visibleInternalOrgs = allInternalOrgs.slice(0, internalShown);
  const visibleExternalOrgs = allExternalOrgs.slice(0, externalShown);
  const showGroupLabels = allInternalOrgs.length > 0 && allExternalOrgs.length > 0;

  // Per-group "has more": unrevealed loaded items, or a live server cursor for
  // that group (each group is paged independently with PAGE_SIZE of its own kind).
  const internalHasMore =
    internalShown < allInternalOrgs.length || (internalServerHasMore ?? pagination.hasMore);
  const externalHasMore =
    externalShown < allExternalOrgs.length || (externalServerHasMore ?? pagination.hasMore);

  const handleLoadMoreInternal = async () => {
    setInternalShown(internalShown + PAGE_SIZE);
    if (allInternalOrgs.length > internalShown) return;
    if (onLoadMoreGroup && internalServerHasMore) {
      await onLoadMoreGroup("internal");
      return;
    }
    // Legacy combined pagination: lock the other group at its current visible
    // count so items arriving in the same combined page don't auto-reveal there.
    if (pagination.hasMore) {
      setExternalShown(visibleExternalOrgs.length);
      await onLoadMore();
    }
  };

  const handleLoadMoreExternal = async () => {
    setExternalShown(externalShown + PAGE_SIZE);
    if (allExternalOrgs.length > externalShown) return;
    if (onLoadMoreGroup && externalServerHasMore) {
      await onLoadMoreGroup("external");
      return;
    }
    if (pagination.hasMore) {
      setInternalShown(visibleInternalOrgs.length);
      await onLoadMore();
    }
  };

  const organizationsLeading = (
    <div className="right-panel-section-toolbar">
      <div
        className="right-panel-section-field"
        role="group"
        aria-label={t("rightPanel.sortOrganizations")}
      >
        <span>{t("rightPanel.sortOrganizations")}</span>
        <SelectControl
          detached
          value={organizationsNameSort}
          onChange={(e) =>
            onOrganizationsNameSortChange(e.target.value as NameSort)
          }
        >
          {/* TODO(demo-feedback): add collaboration/size sorts here ("most shared
              researchers" for an org's related orgs, "most works" for a person's
              affiliations). Needs a numeric metric in the org list query plus an
              org keyset sort key (the people lists do this via PEOPLE_*_SORT_KEY;
              the org query is currently name/hierarchy-keyset only). */}
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
        </SelectControl>
      </div>
      <label className="right-panel-section-field">
        <input
          type="search"
          className="right-panel-toolbar-input right-panel-toolbar-input--grow"
          placeholder={t("rightPanel.searchByName")}
          value={nameFilter}
          onChange={(e) => onNameFilterChange(e.target.value)}
          aria-label={t("rightPanel.searchByName")}
        />
      </label>
    </div>
  );

  return (
    <CollapsibleCard
      title={t("rightPanel.organizations")}
      icon={<IconOrganization className="collapsible-card-icon-svg" />}
      totalCount={organizations.length}
      filteredCount={organizations.length}
      hasMore={pagination.hasMore}
      totalCountAuthoritative={totalCountAuthoritative}
      loading={pagination.loading}
      filterPending={filterPending}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={t("rightPanel.emptyOrganizations")}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={!!nameFilter}
      skeletonVariant="organization"
      leadingContent={organizationsLeading}
    >
      {allInternalOrgs.length > 0 && (
        <>
          {showGroupLabels && (
            <p className="collaborators-group-label">{t("rightPanel.internalOrganizations")}</p>
          )}
          <OrgList orgs={visibleInternalOrgs} onSelectEntity={onSelectEntity} />
          {internalHasMore && (
            <div
              className="load-more-row"
              ref={allExternalOrgs.length === 0 ? loadMoreRowRef : undefined}
            >
              <button
                type="button"
                className="btn btn--md btn--block"
                onClick={handleLoadMoreInternal}
                disabled={pagination.loading}
              >
                {pagination.loading ? t("rightPanel.loadingMore") : t("rightPanel.loadMore")}
              </button>
            </div>
          )}
        </>
      )}
      {allExternalOrgs.length > 0 && (
        <>
          {showGroupLabels && (
            <p className="collaborators-group-label">{t("rightPanel.externalOrganizations")}</p>
          )}
          <OrgList orgs={visibleExternalOrgs} onSelectEntity={onSelectEntity} />
          {externalHasMore && (
            <div className="load-more-row" ref={loadMoreRowRef}>
              <button
                type="button"
                className="btn btn--md btn--block"
                onClick={handleLoadMoreExternal}
                disabled={pagination.loading}
              >
                {pagination.loading ? t("rightPanel.loadingMore") : t("rightPanel.loadMore")}
              </button>
            </div>
          )}
        </>
      )}
      <ConnectionListLoadMoreSkeleton
        variant="organization"
        loading={pagination.loading}
        hasLoadedItems={organizations.length > 0}
      />
    </CollapsibleCard>
  );
}

export default OrganizationsSection;
