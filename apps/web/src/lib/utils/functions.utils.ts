export function navClass(active: boolean, activeClass?: string) {
  return `nav-link${active ? " active" : ""}${
    activeClass ? ` ${activeClass}` : ""
  } f-row a-center g-4 py-3 px-4`;
}
