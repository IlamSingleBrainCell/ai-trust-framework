# V2.4 guided product demo

## Open the workspace

Choose the [private hosted demo](https://ai-trust-studio-v24-7fa1.chattyfrog8.chatgpt.site) with the owner's account, or double-click `demo/index.html` in a local checkout. For a downloaded repository ZIP, extract the whole archive first. The page needs two shared files from the adjacent dashboard directory.

You enter Northstar Labs as a fictional administrator. **Sign out** clears the session. **Enter demo workspace** opens a fresh one without asking for credentials. The private host checks its own access separately. No sample account can sign in to the enterprise API.

## Give a five-minute walkthrough

Choose **Take tour** or explore the sidebar. On narrow screens use the menu at the top.

1. On **Overview**, switch the chart between requests and spend. Change the time range and compare the previous period.
2. In **Application builder**, try Support assistant, Policy guide and Product finder. Enter `Welcome! {input}` in the reply template and save a revision. Run the example, then try `zebra` for abstention and `demo-forbidden` for a policy block.
3. In **Marketplace**, install Support reply. Open the builder, choose **Use example** and run another preview. Remove Citations to see how the sample response changes.
4. In **Trust Centre**, expand Calibration review and export the sample report. The sample score of 94 still has an outstanding review.
5. **FinOps** shows illustrative daily costs. **Access & keys** lists fictional roles. **Customer portal** lets you mark a notice read and download a sample invoice.
6. Choose **Reset demo** and confirm to clear changes. Reloading also resets the session.

## Boundaries and deployment

The standalone demo is a browser simulation with fixed December 2026 sample data. It makes no API calls, submits no payments, issues no credentials, and cannot publish an application. The score, gates and daily activity are illustrative. Changing templates or plugins does not recalculate evidence. Do not enter private information.

The real [enterprise console](enterprise.md) uses PostgreSQL and authenticated APIs. The sidebar exposes the builder only on workflow-enabled plans. Use **Access & keys** for membership and key management. **Trust Centre** displays available workspace reports and evidence. **FinOps** charts up to seven active UTC days. Published apps still require the [V2.3 approval workflow](builder.md). Deploy the V2.4 service and dashboard assets together. No database change is needed for an installation already migrated to V2.3.

To reproduce the static hosted bundle in an empty output directory, copy only `demo/index.html`, `demo/studio.css`, `demo/studio.js`, `dashboard/admin.shell.js` and `dashboard/admin.shell.css`. In the copied HTML replace both `../dashboard/` references with an empty string. Keep the host owner-private. The GitHub workflow tests the standalone source and enterprise console separately in Chrome. Merging changes does not automatically republish the hosted copy.
