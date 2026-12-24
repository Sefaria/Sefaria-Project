import { Page } from "@playwright/test"
import { changeLanguage } from "../utils"
import { LANGUAGES } from '../globals'
import { Banner } from "./banner"
import { TextsPage } from "./textsPage"
import { TopicsPage } from "./topicsPage"
import { CommunityPage } from "./communityPage"
import { DonatePage } from "./donatePage"
import { LoginPage } from "./loginPage"
import { SignUpPage } from "./signupPage"
import { SearchPage } from "./searchPage"
import { UserMenu } from "./userMenu"
import { SourceTextPage } from "./sourceTextPage"
import { SheetEditorPage } from "./sheetEditorPage"
import { ModuleHeaderPage } from "./moduleHeaderPage"
import { ModuleSidebarPage } from "./moduleSidebarPage"
import { ProfilePage } from "./profilePage"
import { EditProfilePage } from "./editProfilePage"
import { AccountSettingsPage } from "./accountSettingsPage"
import { LibraryAssistantPage } from "./libraryAssistantPage"
import { LibraryAssistantQ4Page } from "./libraryAssistantQ4Page"
import { ResourcePanelPage } from "./resourcePanelPage"
import { MobileHamburgerPage } from "./mobileHamburgerPage"
import { VoicesTopicPage } from "./voicesTopicPage"
import { LibraryTopicPage } from "./libraryTopicPage"
import { ReaderScrollPage } from "./readerScrollPage"
import { MobileSurfacesPage } from "./mobileSurfacesPage"
import { VoicesBookmarksPage } from "./voicesBookmarksPage"
import { InterfaceStringsPage } from "./interfaceStringsPage"
import { UserHistoryCookiePage } from "./userHistoryCookiePage"
import { LinkExplorerPage } from "./linkExplorerPage"
import { DevelopersShellPage } from "./developers/developersShellPage"
import { DevelopersHomePage } from "./developers/developersHomePage"
import { DevelopersDocsPage } from "./developers/developersDocsPage"
import { DevelopersReferencePage } from "./developers/developersReferencePage"
import { DevelopersTryItPage } from "./developers/developersTryItPage"
import { DevelopersSearchPage } from "./developers/developersSearchPage"
import { DevelopersCopyPage } from "./developers/developersCopyPage"
import { DevelopersGalleryPage } from "./developers/developersGalleryPage"
import { DevelopersEditorPage } from "./developers/developersEditorPage"
import { CurrentlyLearningPage } from "./currentlyLearningPage"
import { LibraryAssistantSettingsPage } from "./libraryAssistantSettingsPage"
import { MySiddurPage } from "./mySiddurPage"


export class PageManager {
    private readonly page: Page
    private readonly banner: Banner
    private readonly textsPage: TextsPage
    private readonly topicsPage: TopicsPage
    private readonly communityPage: CommunityPage
    private readonly donatePage: DonatePage
    private readonly loginPage: LoginPage
    private readonly signupPage: SignUpPage
    private readonly searchPage: SearchPage
    private readonly userMenu: UserMenu
    private readonly sourceTextPage: SourceTextPage
    private readonly sheetEditorPage: SheetEditorPage
    private readonly moduleHeaderPage: ModuleHeaderPage
    private readonly moduleSidebarPage: ModuleSidebarPage
    private readonly profilePage: ProfilePage
    private readonly editProfilePage: EditProfilePage
    private readonly accountSettingsPage: AccountSettingsPage
    private readonly libraryAssistantPage: LibraryAssistantPage
    private readonly libraryAssistantQ4Page: LibraryAssistantQ4Page
    private readonly resourcePanelPage: ResourcePanelPage
    private readonly mobileHamburgerPage: MobileHamburgerPage
    private readonly voicesTopicPage: VoicesTopicPage
    private readonly libraryTopicPage: LibraryTopicPage
    private readonly readerScrollPage: ReaderScrollPage
    private readonly mobileSurfacesPage: MobileSurfacesPage
    private readonly voicesBookmarksPage: VoicesBookmarksPage
    private readonly interfaceStringsPage: InterfaceStringsPage
    private readonly userHistoryCookiePage: UserHistoryCookiePage
    private readonly linkExplorerPage: LinkExplorerPage
    // Developer portal (developers.<domain>); contract C7, devportal/contracts/C7_page_objects.md
    private readonly developersShellPage: DevelopersShellPage
    private readonly developersHomePage: DevelopersHomePage
    private readonly developersDocsPage: DevelopersDocsPage
    private readonly developersReferencePage: DevelopersReferencePage
    private readonly developersTryItPage: DevelopersTryItPage
    private readonly developersSearchPage: DevelopersSearchPage
    private readonly developersCopyPage: DevelopersCopyPage
    private readonly developersGalleryPage: DevelopersGalleryPage
    private readonly developersEditorPage: DevelopersEditorPage
    private readonly currentlyLearningPage: CurrentlyLearningPage
    private readonly libraryAssistantSettingsPage: LibraryAssistantSettingsPage
    private readonly mySiddurPage: MySiddurPage



    constructor(page: Page, language: string) {
        this.page = page
        this.banner = new Banner(page, language)
        this.textsPage = new TextsPage(page, language)
        this.topicsPage = new TopicsPage(page, language)
        this.communityPage = new CommunityPage(page, language)
        this.donatePage = new DonatePage(page, language)
        this.loginPage = new LoginPage(page, language)
        this.signupPage = new SignUpPage(page, language)
        this.searchPage = new SearchPage(page, language)
        this.userMenu = new UserMenu(page, language)
        this.sourceTextPage = new SourceTextPage(page, language)
        this.sheetEditorPage = new SheetEditorPage(page, language)
        this.moduleHeaderPage = new ModuleHeaderPage(page, language)
        this.moduleSidebarPage = new ModuleSidebarPage(page, language)
        this.profilePage = new ProfilePage(page, language)
        this.editProfilePage = new EditProfilePage(page, language)
        this.accountSettingsPage = new AccountSettingsPage(page, language)
        this.libraryAssistantPage = new LibraryAssistantPage(page, language)
        this.libraryAssistantQ4Page = new LibraryAssistantQ4Page(page, language)
        this.resourcePanelPage = new ResourcePanelPage(page, language)
        this.mobileHamburgerPage = new MobileHamburgerPage(page, language)
        this.voicesTopicPage = new VoicesTopicPage(page, language)
        this.libraryTopicPage = new LibraryTopicPage(page, language)
        this.readerScrollPage = new ReaderScrollPage(page, language)
        this.mobileSurfacesPage = new MobileSurfacesPage(page, language)
        this.voicesBookmarksPage = new VoicesBookmarksPage(page, language)
        this.interfaceStringsPage = new InterfaceStringsPage(page, language)
        this.userHistoryCookiePage = new UserHistoryCookiePage(page, language)
        this.linkExplorerPage = new LinkExplorerPage(page, language)
        this.developersShellPage = new DevelopersShellPage(page, language)
        this.developersHomePage = new DevelopersHomePage(page, language)
        this.developersDocsPage = new DevelopersDocsPage(page, language)
        this.developersReferencePage = new DevelopersReferencePage(page, language)
        this.developersTryItPage = new DevelopersTryItPage(page, language)
        this.developersSearchPage = new DevelopersSearchPage(page, language)
        this.developersCopyPage = new DevelopersCopyPage(page, language)
        this.developersGalleryPage = new DevelopersGalleryPage(page, language)
        this.developersEditorPage = new DevelopersEditorPage(page, language)
        this.currentlyLearningPage = new CurrentlyLearningPage(page, language)
        this.libraryAssistantSettingsPage = new LibraryAssistantSettingsPage(page, language)
        this.mySiddurPage = new MySiddurPage(page, language)

    }

    navigateFromBannerTo() {
        // This method is used to navigate to different pages using the banner
        return this.banner
    }

    onTextsPage() {
        return this.textsPage
    }

    onTopicsPage() {
        return this.topicsPage
    }

    onCommunityPage() {
        return this.communityPage
    }

    onDonatePage() {
        return this.donatePage
    }

    onLoginPage() {
        return this.loginPage
    }

    onSignUpPage() {
        return this.signupPage
    }

    onSearchPage() {
        return this.searchPage
    }

    onUserMenu() {
        return this.userMenu
    }

    onSourceTextPage() {
        return this.sourceTextPage
    }

    onSourceSheetEditorPage() {
        return this.sheetEditorPage
    }

    onModuleHeader() {
        return this.moduleHeaderPage
    }

    onModuleSidebar() {
        return this.moduleSidebarPage
    }

    onProfilePage() {
        return this.profilePage
    }

    onEditProfilePage() {
        return this.editProfilePage
    }

    onAccountSettingsPage() {
        return this.accountSettingsPage
    }

    onLibraryAssistant() {
        return this.libraryAssistantPage
    }

    onLibraryAssistantQ4() {
        return this.libraryAssistantQ4Page
    }

    onResourcePanel() {
        return this.resourcePanelPage
    }

    onMobileHamburger() {
        return this.mobileHamburgerPage
    }

    onVoicesTopic() {
        return this.voicesTopicPage
    }

    onLibraryTopic() {
        return this.libraryTopicPage
    }

    onReaderScroll() {
        return this.readerScrollPage
    }

    onMobileSurfaces() {
        return this.mobileSurfacesPage
    }

    onVoicesBookmarks() {
        return this.voicesBookmarksPage
    }

    onInterfaceStrings() {
        return this.interfaceStringsPage
    }

    onUserHistoryCookie() {
        return this.userHistoryCookiePage
    }
    onLinkExplorer() {
        return this.linkExplorerPage
    }
    onLibraryAssistantSettings() {
        return this.libraryAssistantSettingsPage
    }

    // ---- Developer portal ----

    onDevelopersShell() {
        return this.developersShellPage
    }

    onDevelopersHome() {
        return this.developersHomePage
    }

    onDevelopersDocs() {
        return this.developersDocsPage
    }

    onDevelopersReference() {
        return this.developersReferencePage
    }

    onDevelopersTryIt() {
        return this.developersTryItPage
    }

    onDevelopersSearch() {
        return this.developersSearchPage
    }

    onDevelopersCopyPage() {
        return this.developersCopyPage
    }

    onDevelopersGallery() {
        return this.developersGalleryPage
    }

    onDevelopersEditor() {
        return this.developersEditorPage
    }

    onMySiddur() {
        return this.mySiddurPage
    }

    onCurrentlyLearning() {
        return this.currentlyLearningPage
    }


}