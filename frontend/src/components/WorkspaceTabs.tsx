import * as Tabs from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

export type WorkspaceTab = {
  value: string;
  label: string;
  badge?: string | number;
  content: ReactNode;
};

export function WorkspaceTabs({
  tabs,
  defaultValue,
  value,
  onValueChange,
  label
}: {
  tabs: WorkspaceTab[];
  defaultValue?: string;
  value?: string;
  onValueChange?: (value: string) => void;
  label: string;
}) {
  const initialValue = defaultValue ?? tabs[0]?.value;
  return (
    <Tabs.Root
      className="workspaceTabs"
      defaultValue={value === undefined ? initialValue : undefined}
      value={value}
      onValueChange={onValueChange}
    >
      <Tabs.List className="workspaceTabList" aria-label={label}>
        {tabs.map((tab) => (
          <Tabs.Trigger className="workspaceTab" key={tab.value} value={tab.value}>
            <span>{tab.label}</span>
            {tab.badge !== undefined && <small>{tab.badge}</small>}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      {tabs.map((tab) => (
        <Tabs.Content className="workspaceTabContent" key={tab.value} value={tab.value}>
          {tab.content}
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
}
