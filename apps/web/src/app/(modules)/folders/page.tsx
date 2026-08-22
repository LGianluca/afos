import { CollectionPage } from "@/lib/components/collectionPage/collectionPage";
import { copy } from "@/lib/i18n";

export default function FoldersPage() {
  return (
    <CollectionPage
      eyebrow={copy.navigation.operationalFolders}
      title={copy.foldersPage.title}
      lede={copy.foldersPage.lede}
      items={copy.operationalFolders.map((folder) => ({
        id: folder.id,
        href: `/folders/${folder.id}`,
        title: folder.name,
        label: copy.foldersPage.cardLabel,
        description: folder.intro,
        metadata: copy.foldersPage.metadata(folder.prompts.length),
      }))}
    />
  );
}
