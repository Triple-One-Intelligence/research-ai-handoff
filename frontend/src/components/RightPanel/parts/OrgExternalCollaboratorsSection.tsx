// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import type { PersonRef } from "../../../types/types";
import { IconPeople, IconPerson } from "../../../assets/icons";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import { SelectControl } from "../../common/SelectControl";
import CollapsibleCard from "../CollapsibleCard";

interface OrgExternalCollaboratorsSectionProps {
  items: PersonRef[];
  loading: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

// External collaborators arrive ranked by shared publications. The list is small
// and fully loaded, so the extra sorts re-order it client-side (no refetch).
type ExtCollabSort = "shared_desc" | "recent_desc" | "name_asc";

function OrgExternalCollaboratorsSection({
  items,
  loading,
  open,
  onOpenChange,
}: OrgExternalCollaboratorsSectionProps) {
  const { t } = useTranslation();
  const [sort, setSort] = useState<ExtCollabSort>("shared_desc");

  const sortedItems = useMemo(() => {
    const arr = [...items];
    const shared = (p: PersonRef) => p.shared_outputs ?? 0;
    const recent = (p: PersonRef) => p.last_collaboration_year ?? 0;
    if (sort === "name_asc") {
      arr.sort((a, b) => a.name.localeCompare(b.name));
    } else if (sort === "recent_desc") {
      arr.sort((a, b) => recent(b) - recent(a) || shared(b) - shared(a) || a.name.localeCompare(b.name));
    } else {
      arr.sort((a, b) => shared(b) - shared(a) || recent(b) - recent(a) || a.name.localeCompare(b.name));
    }
    return arr;
  }, [items, sort]);

  // The section is optional context: when the org has no external collaborators
  // (and nothing is loading), drop the card entirely instead of showing an
  // empty shell.
  if (!loading && items.length === 0) {
    return null;
  }

  const leadingContent = (
    <div className="right-panel-section-toolbar">
      <div
        className="right-panel-section-field"
        role="group"
        aria-label={t("rightPanel.sortCollaborators")}
      >
        <span>{t("rightPanel.sortCollaborators")}</span>
        <SelectControl detached value={sort} onChange={(e) => setSort(e.target.value as ExtCollabSort)}>
          <option value="shared_desc">{t("rightPanel.sharedDesc")}</option>
          <option value="recent_desc">{t("rightPanel.recentCollabDesc")}</option>
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
        </SelectControl>
      </div>
    </div>
  );

  return (
    <CollapsibleCard
      title={t("rightPanel.externalCollaborators")}
      icon={<IconPeople className="collapsible-card-icon-svg" />}
      totalCount={items.length}
      filteredCount={items.length}
      hasMore={false}
      loading={loading}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={t("rightPanel.emptyExternalCollaborators")}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={false}
      leadingContent={leadingContent}
    >
      <ul className="connection-list">
        {sortedItems.map((p) => (
          <li key={p.author_id}>
            <Link
              className="connection-item person clickable external"
              title={t("rightPanel.externalPersonTooltip")}
              to={`/person/${p.author_id}`}
            >
              <span className="entity-type-badge person" aria-hidden>
                <IconPerson />
              </span>
              <ExpandableTruncatedText
                text={p.name}
                lines={2}
                expandLabel={t("rightPanel.showFullName")}
                collapseLabel={t("rightPanel.hideFullName")}
              />
            </Link>
          </li>
        ))}
      </ul>
    </CollapsibleCard>
  );
}

export default OrgExternalCollaboratorsSection;
