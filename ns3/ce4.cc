/*
 * ns-3.43：真实二层接入 + 三层路由，控制器事件模拟（无 OpenFlow）。
 * H1,H2 -- S1(bridge) -- R1 --10Mbps/5ms-- R2 -- S4(bridge) -- H3,H5
 *                        \--100Mbps/7ms-- R3 --100Mbps/4ms--/
 * S1/S4 不装 IP 栈。每条独立接入 CSMA 链路 100Mbps/10us。
 * 学生模型由 Python 预测故障，教师控制器执行固定窗口上限与优先级规则。
 * 本通用场景也支持路由切换供扩展演示；课堂默认保留主路径。
 * SUM/BG loss 是 [measureAt,stop) IP发送尝试在排空后仍未接收的比例，含TCP重传，
 * 不等于TCP应用永久丢失率；goodput是在同一时间区间内应用接收的有效字节。
 */
#include "ns3/applications-module.h"
#include "ns3/bridge-module.h"
#include "ns3/core-module.h"
#include "ns3/csma-module.h"
#include "ns3/error-model.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/internet-module.h"
#include "ns3/ipv4-l3-protocol.h"
#include "ns3/ipv4-queue-disc-item.h"
#include "ns3/network-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/traffic-control-module.h"
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <limits>
#include <map>
#include <tuple>
using namespace ns3;
NS_LOG_COMPONENT_DEFINE("CE4");

static bool g_aiOn = false;
static double g_cwndGain = 1.0;
static double g_bdpBytes = 10e6 / 8.0 * 0.01008;
static Ptr<TcpSocketState> g_businessState;

// 只安装在H1。保留NewReno丢包减半/超时行为；规则执行器自身不是学习算法。
class TcpAiCwnd : public TcpNewReno
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::TcpAiCwnd").SetParent<TcpNewReno>()
            .SetGroupName("Internet").AddConstructor<TcpAiCwnd>();
        return tid;
    }
    TcpAiCwnd() = default;
    TcpAiCwnd(const TcpAiCwnd& other) : TcpNewReno(other) {}
    std::string GetName() const override { return "TcpAiCwnd"; }
    Ptr<TcpCongestionOps> Fork() override { return CopyObject<TcpAiCwnd>(this); }
    void Init(Ptr<TcpSocketState> tcb) override { g_businessState = tcb; }
    static uint32_t Target(uint32_t segment)
    { return std::max<uint32_t>(4 * segment, static_cast<uint32_t>(g_cwndGain * g_bdpBytes)); }
    static void Cap(Ptr<TcpSocketState> tcb)
    {
        if (g_aiOn && tcb)
        {
            uint32_t cap = Target(tcb->m_segmentSize);
            if (tcb->m_cWnd > cap) { tcb->m_cWnd = cap; }
            if (tcb->m_cWndInfl > cap) { tcb->m_cWndInfl = cap; }
        }
    }
    void IncreaseWindow(Ptr<TcpSocketState> tcb, uint32_t acked) override
    { TcpNewReno::IncreaseWindow(tcb, acked); Cap(tcb); }
};
NS_OBJECT_ENSURE_REGISTERED(TcpAiCwnd);

// 两个优先级共享总40包容量。所有组预装，动作只改TOS，不换队列不扩容。
class SharedPrioQueueDisc : public PrioQueueDisc
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::SharedPrioQueueDisc").SetParent<PrioQueueDisc>()
            .SetGroupName("TrafficControl").AddConstructor<SharedPrioQueueDisc>();
        return tid;
    }
  private:
    bool DoEnqueue(Ptr<QueueDiscItem> item) override
    {
        if (GetNPackets() >= 40)
        { DropBeforeEnqueue(item, "Shared 40-packet limit"); return false; }
        auto ip = DynamicCast<Ipv4QueueDiscItem>(item);
        uint32_t band = ip && ((ip->GetHeader().GetTos() & 0xfc) == 0x10) ? 0 : 1;
        return GetQueueDiscClass(band)->GetQueueDisc()->Enqueue(item);
    }
};
NS_OBJECT_ENSURE_REGISTERED(SharedPrioQueueDisc);

static const double WIN = 0.5;
static const uint32_t SEGMENT = 1448;
static double g_stop = 18, g_faultAt = 3, g_measureAt = -1;
static bool g_traceCwnd = false;
static double w_sinkBytes = 0, w_rttSum = 0, w_txBytes = 0;
static uint32_t w_rttN = 0, w_cwndCuts = 0, w_qSum = 0, w_qN = 0;
static uint32_t w_dropNoRoute = 0, w_dropTtl = 0, w_dropIfDown = 0;
static uint32_t w_rxErrCore = 0, w_rxErrAccess = 0, g_lastCwnd = 0;
static uint64_t g_qDropsPrev = 0;
static double g_goodputBytes[2] = {0, 0}, g_rttSum = 0;
static uint64_t g_rttN = 0;
static Ptr<QueueDisc> g_bottleneckQd;
static Ptr<Ipv4> g_r1Ipv4;
static uint32_t g_primaryIf = 0;
static bool InMeasure()
{ double t = Simulator::Now().GetSeconds(); return t >= g_measureAt && t < g_stop; }
static void OnSinkRx(uint32_t flow, Ptr<const Packet> p, const Address&)
{
    if (flow == 0) { w_sinkBytes += p->GetSize(); }
    if (InMeasure()) { g_goodputBytes[flow] += p->GetSize(); }
}
static void OnRtt(Time, Time rtt)
{
    w_rttSum += rtt.GetSeconds() * 1000; ++w_rttN;
    if (InMeasure()) { g_rttSum += rtt.GetSeconds() * 1000; ++g_rttN; }
}
static void OnCwnd(uint32_t oldV, uint32_t newV)
{
    if (newV < oldV * 0.8) { ++w_cwndCuts; }
    g_lastCwnd = newV;
    if (g_traceCwnd)
    { std::cout << "CWND," << std::fixed << std::setprecision(6)
        << Simulator::Now().GetSeconds() << ',' << oldV << ',' << newV << '\n'; }
}
static void OnPrimaryTx(Ptr<const Packet> p) { w_txBytes += p->GetSize(); }
static void OnRxErrCore(Ptr<const Packet>) { ++w_rxErrCore; }
static void OnRxErrAccess(Ptr<const Packet>) { ++w_rxErrAccess; }
static void OnIpDrop(std::string, const Ipv4Header&, Ptr<const Packet>,
    Ipv4L3Protocol::DropReason why, Ptr<Ipv4>, uint32_t)
{
    if (why == Ipv4L3Protocol::DROP_NO_ROUTE) { ++w_dropNoRoute; }
    if (why == Ipv4L3Protocol::DROP_TTL_EXPIRED) { ++w_dropTtl; }
    if (why == Ipv4L3Protocol::DROP_INTERFACE_DOWN) { ++w_dropIfDown; }
}
static void SampleQueue()
{
    w_qSum += g_bottleneckQd->GetNPackets(); ++w_qN;
    if (Simulator::Now().GetSeconds() + 0.02 < g_stop)
    { Simulator::Schedule(MilliSeconds(20), &SampleQueue); }
}
static void Tick()
{
    double t = Simulator::Now().GetSeconds();
    // Root已累计child drop；再加child会重复计算。
    uint64_t qd = g_bottleneckQd->GetStats().nTotalDroppedPackets;
    std::cout << "TELE," << std::fixed << std::setprecision(2) << t << ','
        << std::setprecision(6) << w_sinkBytes * 8 / WIN / 1e6 << ','
        << (w_rttN ? w_rttSum / w_rttN : 0) << ','
        << static_cast<double>(g_lastCwnd) / SEGMENT << ',' << w_cwndCuts << ','
        << (w_qN ? static_cast<double>(w_qSum) / w_qN : 0) << ','
        << qd - g_qDropsPrev << ',' << w_txBytes * 8 / WIN / 10e6 * 100 << ','
        << w_dropNoRoute << ',' << w_dropTtl << ',' << w_dropIfDown << ','
        << w_rxErrCore << ',' << w_rxErrAccess << ','
        << (g_r1Ipv4->IsUp(g_primaryIf) ? 1 : 0) << '\n';
    g_qDropsPrev = qd;
    w_sinkBytes = w_rttSum = w_txBytes = 0;
    w_rttN = w_cwndCuts = w_qSum = w_qN = 0;
    w_dropNoRoute = w_dropTtl = w_dropIfDown = w_rxErrCore = w_rxErrAccess = 0;
    if (t + WIN <= g_stop + 1e-8) { Simulator::Schedule(Seconds(WIN), &Tick); }
}

// 精确发送cohort，排除窗口前发包，排空期允许窗口末尾在途包到达。
using PacketKey = std::tuple<uint64_t, uint16_t, uint32_t, uint32_t, uint8_t>;
struct Pending { Time sent; uint32_t flow; };
struct CohortStats
{
    uint64_t tx = 0, rx = 0, jitterPairs = 0;
    double delay = 0, jitter = 0;
    std::map<uint16_t, double> lastFlowDelay;
};
static std::map<PacketKey, Pending> g_pending;
static CohortStats g_cohort[2];
static PacketKey Key(const Ipv4Header& h, Ptr<const Packet> p)
{ return {p->GetUid(), h.GetIdentification(), h.GetSource().Get(),
    h.GetDestination().Get(), h.GetProtocol()}; }
static int Flow(const Ipv4Header& h, Ptr<const Packet> p, uint16_t& port)
{
    port = 0;
    if (h.GetProtocol() == 6)
    {
        TcpHeader tcp; p->PeekHeader(tcp); port = tcp.GetDestinationPort();
        if (port == 5001) { return 0; }
        if (port == 6002 || port == 6003) { return 1; }
    }
    if (h.GetProtocol() == 17)
    {
        UdpHeader udp; p->PeekHeader(udp); port = udp.GetDestinationPort();
        if (port == 6001) { return 1; }
    }
    return -1;
}
static void OnSourceIp(const Ipv4Header& h, Ptr<const Packet> p, uint32_t)
{
    if (!InMeasure()) { return; }
    uint16_t port; int flow = Flow(h, p, port);
    if (flow < 0) { return; }
    auto inserted = g_pending.emplace(Key(h, p), Pending{Simulator::Now(), static_cast<uint32_t>(flow)});
    NS_ABORT_MSG_IF(!inserted.second, "Duplicate IP cohort key");
    ++g_cohort[flow].tx;
}
static void OnDestIp(const Ipv4Header& h, Ptr<const Packet> p, uint32_t)
{
    auto it = g_pending.find(Key(h, p));
    if (it == g_pending.end()) { return; }
    uint16_t port; Flow(h, p, port);
    auto& s = g_cohort[it->second.flow];
    double delay = (Simulator::Now() - it->second.sent).GetSeconds() * 1000;
    auto previous = s.lastFlowDelay.find(port);
    if (previous != s.lastFlowDelay.end())
    { s.jitter += std::abs(delay - previous->second); ++s.jitterPairs; }
    s.lastFlowDelay[port] = delay;
    s.delay += delay; ++s.rx;
    g_pending.erase(it);
}
static void SetNetRoute(Ptr<Node> node, Ipv4Address net, Ipv4Address hop, uint32_t iface)
{
    Ipv4StaticRoutingHelper helper;
    auto sr = helper.GetStaticRouting(node->GetObject<Ipv4>());
    for (uint32_t i = 0; i < sr->GetNRoutes();)
    {
        auto route = sr->GetRoute(i);
        if (route.IsNetwork() && route.GetDestNetwork() == net) { sr->RemoveRoute(i); }
        else { ++i; }
    }
    sr->AddNetworkRouteTo(net, Ipv4Mask("255.255.255.0"), hop, iface);
}
static uint32_t IfOf(Ptr<Node> n, Ptr<NetDevice> d)
{ return n->GetObject<Ipv4>()->GetInterfaceForDevice(d); }

int main(int argc, char* argv[])
{
    std::string fault = "none";
    double bg = 0.5, bgBurst = 9, demand = 0, healAt = -1, drain = 2;
    uint32_t aiCwnd = 0, prio = 0, reroute = 0, seed = 1;
    CommandLine cmd(__FILE__);
    cmd.AddValue("fault", "none|congestion|link_down|port_blocked|vlan_conflict|routing_error", fault);
    cmd.AddValue("faultAt", "fault injection time (s)", g_faultAt);
    cmd.AddValue("stop", "end of offered traffic and measurement (s)", g_stop);
    cmd.AddValue("measureAt", "measurement start (s), negative = faultAt", g_measureAt);
    cmd.AddValue("drain", "cleanup interval after stop (s)", drain);
    cmd.AddValue("bg", "initial UDP background offered rate (Mbps)", bg);
    cmd.AddValue("bgBurst", "congestion TCP total app rate; UDP adds 10% (Mbps)", bgBurst);
    cmd.AddValue("demand", "business TCP app rate (Mbps), 0 = unlimited BulkSend", demand);
    cmd.AddValue("healAt", "controller action time (s), negative = disabled", healAt);
    cmd.AddValue("aiCwnd", "apply configured CWND cap at healAt", aiCwnd);
    cmd.AddValue("cwndGain", "configured multiplier of propagation BDP", g_cwndGain);
    cmd.AddValue("prio", "prioritize business TCP using IP TOS at healAt", prio);
    cmd.AddValue("reroute", "switch both complete LAN routes via R3 at healAt", reroute);
    cmd.AddValue("traceCwnd", "output every business cwnd transition", g_traceCwnd);
    cmd.AddValue("seed", "ns-3 random run number", seed);
    cmd.Parse(argc, argv);
    if (g_measureAt < 0) { g_measureAt = g_faultAt; }
    NS_ABORT_MSG_IF(g_measureAt < 0 || g_measureAt >= g_stop || drain <= 0 ||
        g_faultAt < 0 || g_faultAt >= g_stop || demand < 0 || bg < 0 ||
        bgBurst <= 0 || g_cwndGain <= 0, "Invalid simulation parameters");
    NS_ABORT_MSG_IF(fault != "none" && fault != "congestion" && fault != "link_down" &&
        fault != "port_blocked" && fault != "vlan_conflict" && fault != "routing_error", "Unknown fault");
    RngSeedManager::SetSeed(1); RngSeedManager::SetRun(seed);
    Config::SetDefault("ns3::TcpL4Protocol::SocketType", TypeIdValue(TcpNewReno::GetTypeId()));
    Config::SetDefault("ns3::TcpSocket::SegmentSize", UintegerValue(SEGMENT));
    Config::SetDefault("ns3::TcpSocket::InitialCwnd", UintegerValue(10));

    // IDs:0 H1,1 H2,2 S1,3 R1,4 R2,5 R3,6 S4,7 H3,8 H5.
    NodeContainer nodes; nodes.Create(9);
    auto H1 = nodes.Get(0), H2 = nodes.Get(1), S1 = nodes.Get(2), R1 = nodes.Get(3);
    auto R2 = nodes.Get(4), R3 = nodes.Get(5), S4 = nodes.Get(6);
    auto H3 = nodes.Get(7), H5 = nodes.Get(8);
    NodeContainer ipNodes;
    for (auto i : {0, 1, 3, 4, 5, 7, 8}) { ipNodes.Add(nodes.Get(i)); }
    Ipv4StaticRoutingHelper routing;
    InternetStackHelper internet; internet.SetRoutingHelper(routing); internet.Install(ipNodes);
    H1->GetObject<TcpL4Protocol>()->SetAttribute("SocketType", TypeIdValue(TcpAiCwnd::GetTypeId()));
    CsmaHelper csma;
    csma.SetChannelAttribute("DataRate", StringValue("100Mbps"));
    csma.SetChannelAttribute("Delay", TimeValue(MicroSeconds(10)));
    NetDeviceContainer leftEnds, leftPorts, rightEnds, rightPorts;
    for (auto endpoint : {H1, H2, R1})
    {
        auto d = csma.Install(NodeContainer(endpoint, S1));
        leftEnds.Add(d.Get(0)); leftPorts.Add(d.Get(1));
    }
    for (auto endpoint : {H3, H5, R2})
    {
        auto d = csma.Install(NodeContainer(endpoint, S4));
        rightEnds.Add(d.Get(0)); rightPorts.Add(d.Get(1));
    }
    BridgeHelper bridge; bridge.Install(S1, leftPorts); bridge.Install(S4, rightPorts);
    auto link = [&](Ptr<Node> a, Ptr<Node> b, const char* rate, const char* delay, const char* q = "100p") {
        PointToPointHelper helper;
        helper.SetDeviceAttribute("DataRate", StringValue(rate));
        helper.SetChannelAttribute("Delay", StringValue(delay));
        helper.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue(q));
        return helper.Install(a, b);
    };
    auto mainLink = link(R1, R2, "10Mbps", "5ms", "2p");
    auto backup1 = link(R1, R3, "100Mbps", "7ms");
    auto backup2 = link(R3, R2, "100Mbps", "4ms");
    TrafficControlHelper tc;
    auto root = tc.SetRootQueueDisc("ns3::SharedPrioQueueDisc");
    auto classes = tc.AddQueueDiscClasses(root, 2, "ns3::QueueDiscClass");
    for (auto child : classes)
    { tc.AddChildQueueDisc(root, child, "ns3::FifoQueueDisc", "MaxSize", StringValue("40p")); }
    g_bottleneckQd = tc.Install(mainLink.Get(0)).Get(0);

    Ipv4AddressHelper addresses;
    addresses.SetBase("10.1.1.0", "255.255.255.0"); auto left = addresses.Assign(leftEnds);
    addresses.SetBase("10.1.2.0", "255.255.255.0"); auto right = addresses.Assign(rightEnds);
    addresses.SetBase("10.1.3.0", "255.255.255.0"); auto mainIp = addresses.Assign(mainLink);
    addresses.SetBase("10.1.4.0", "255.255.255.0"); auto backup1Ip = addresses.Assign(backup1);
    addresses.SetBase("10.1.5.0", "255.255.255.0"); auto backup2Ip = addresses.Assign(backup2);
    for (auto h : {H1, H2})
    { routing.GetStaticRouting(h->GetObject<Ipv4>())->SetDefaultRoute(left.GetAddress(2), 1); }
    for (auto h : {H3, H5})
    { routing.GetStaticRouting(h->GetObject<Ipv4>())->SetDefaultRoute(right.GetAddress(2), 1); }
    Ipv4Address leftNet("10.1.1.0"), rightNet("10.1.2.0");
    uint32_t r1Main = IfOf(R1, mainLink.Get(0)), r2Main = IfOf(R2, mainLink.Get(1));
    uint32_t r1Backup = IfOf(R1, backup1.Get(0)), r3Left = IfOf(R3, backup1.Get(1));
    uint32_t r3Right = IfOf(R3, backup2.Get(0)), r2Backup = IfOf(R2, backup2.Get(1));
    SetNetRoute(R1, rightNet, mainIp.GetAddress(1), r1Main);
    SetNetRoute(R2, leftNet, mainIp.GetAddress(0), r2Main);
    SetNetRoute(R3, leftNet, backup1Ip.GetAddress(0), r3Left);
    SetNetRoute(R3, rightNet, backup2Ip.GetAddress(1), r3Right);
    g_r1Ipv4 = R1->GetObject<Ipv4>(); g_primaryIf = r1Main;
    auto coreError = CreateObject<RateErrorModel>();
    coreError->SetUnit(RateErrorModel::ERROR_UNIT_PACKET); coreError->SetRate(1); coreError->Disable();
    mainLink.Get(1)->SetAttribute("ReceiveErrorModel", PointerValue(coreError));
    auto accessError = CreateObject<RateErrorModel>();
    accessError->SetUnit(RateErrorModel::ERROR_UNIT_PACKET); accessError->SetRate(1); accessError->Disable();
    leftPorts.Get(0)->SetAttribute("ReceiveErrorModel", PointerValue(accessError));

    auto addSink = [&](Ptr<Node> host, const char* factory, uint16_t port, uint32_t flow) {
        PacketSinkHelper helper(factory, InetSocketAddress(Ipv4Address::GetAny(), port));
        auto app = helper.Install(host); app.Start(Seconds(0));
        app.Get(0)->TraceConnectWithoutContext("Rx", MakeBoundCallback(&OnSinkRx, flow));
    };
    addSink(H3, "ns3::TcpSocketFactory", 5001, 0);
    addSink(H5, "ns3::UdpSocketFactory", 6001, 1);
    addSink(H5, "ns3::TcpSocketFactory", 6002, 1);
    addSink(H5, "ns3::TcpSocketFactory", 6003, 1);
    ApplicationContainer business;
    if (demand == 0)
    {
        BulkSendHelper h("ns3::TcpSocketFactory", InetSocketAddress(right.GetAddress(0), 5001));
        h.SetAttribute("MaxBytes", UintegerValue(0)); h.SetAttribute("SendSize", UintegerValue(SEGMENT));
        business = h.Install(H1);
    }
    else
    {
        OnOffHelper h("ns3::TcpSocketFactory", InetSocketAddress(right.GetAddress(0), 5001));
        h.SetConstantRate(DataRate(static_cast<uint64_t>(demand * 1e6)), SEGMENT); business = h.Install(H1);
    }
    auto randomStart = CreateObject<UniformRandomVariable>(); randomStart->SetStream(11);
    business.Start(Seconds(1 + randomStart->GetValue(0, 0.2))); business.Stop(Seconds(g_stop));
    OnOffHelper uh("ns3::UdpSocketFactory", InetSocketAddress(right.GetAddress(1), 6001));
    uh.SetConstantRate(DataRate(static_cast<uint64_t>(std::max(bg, 0.000001) * 1e6)), SEGMENT);
    auto udp = uh.Install(H2); udp.Start(Seconds(0.5)); udp.Stop(Seconds(g_stop));
    for (uint16_t port : {6002, 6003})
    {
        OnOffHelper h("ns3::TcpSocketFactory", InetSocketAddress(right.GetAddress(1), port));
        h.SetConstantRate(DataRate(static_cast<uint64_t>(bgBurst * 0.5 * 1e6)), SEGMENT);
        auto app = h.Install(H2);
        // 始终创建应用，保证控制开关不改变heal前随机流分配。
        app.Start(Seconds(fault == "congestion" ? g_faultAt + (port - 6002) * 0.15 : g_stop + 10));
        app.Stop(Seconds(g_stop));
    }
    mainLink.Get(0)->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&OnPrimaryTx));
    mainLink.Get(1)->TraceConnectWithoutContext("PhyRxDrop", MakeCallback(&OnRxErrCore));
    leftPorts.Get(0)->TraceConnectWithoutContext("PhyRxDrop", MakeCallback(&OnRxErrAccess));
    Config::Connect("/NodeList/*/$ns3::Ipv4L3Protocol/Drop", MakeCallback(&OnIpDrop));
    for (auto s : {H1, H2})
    { s->GetObject<Ipv4L3Protocol>()->TraceConnectWithoutContext("SendOutgoing", MakeCallback(&OnSourceIp)); }
    for (auto d : {H3, H5})
    { d->GetObject<Ipv4L3Protocol>()->TraceConnectWithoutContext("LocalDeliver", MakeCallback(&OnDestIp)); }
    auto businessSocket = [&]() -> Ptr<Socket> {
        if (demand == 0) { return DynamicCast<BulkSendApplication>(business.Get(0))->GetSocket(); }
        return DynamicCast<OnOffApplication>(business.Get(0))->GetSocket();
    };
    Simulator::Schedule(Seconds(1.25), [&]() {
        auto socket = businessSocket(); NS_ABORT_MSG_IF(!socket, "Business TCP socket unavailable");
        socket->TraceConnectWithoutContext("RTT", MakeCallback(&OnRtt));
        socket->TraceConnectWithoutContext("CongestionWindow", MakeCallback(&OnCwnd));
    });
    FlowMonitorHelper flowHelper; auto monitor = flowHelper.Install(ipNodes);
    Simulator::Schedule(Seconds(g_faultAt), [&]() {
        std::cout << "FAULT," << g_faultAt << ',' << fault << '\n';
        if (fault == "congestion")
        { udp.Get(0)->SetAttribute("DataRate", DataRateValue(DataRate(static_cast<uint64_t>(bgBurst * 0.1 * 1e6)))); }
        else if (fault == "link_down") { g_r1Ipv4->SetDown(r1Main); coreError->Enable(); }
        else if (fault == "port_blocked") { coreError->Enable(); }
        else if (fault == "vlan_conflict") { accessError->Enable(); }
        else if (fault == "routing_error")
        {
            SetNetRoute(R1, rightNet, backup1Ip.GetAddress(1), r1Backup);
            SetNetRoute(R3, rightNet, backup1Ip.GetAddress(0), r3Left);
        }
    });
    if (healAt >= 0)
    {
        Simulator::Schedule(Seconds(healAt), [&]() {
            if (reroute)
            {
                SetNetRoute(R1, rightNet, backup1Ip.GetAddress(1), r1Backup);
                SetNetRoute(R2, leftNet, backup2Ip.GetAddress(0), r2Backup);
                SetNetRoute(R3, rightNet, backup2Ip.GetAddress(1), r3Right);
                std::cout << "ACT," << healAt << ",route,R1-R3-R2,both_LANs\n";
            }
            if (aiCwnd)
            {
                g_bdpBytes = reroute ? 100e6 / 8.0 * 0.02208 : 10e6 / 8.0 * 0.01008;
                g_aiOn = true; TcpAiCwnd::Cap(g_businessState);
                std::cout << "ACT," << healAt << ",cwnd_gain," << g_cwndGain
                    << ",cap_bytes," << TcpAiCwnd::Target(SEGMENT) << '\n';
            }
            if (prio)
            {
                businessSocket()->SetIpTos(0x10);
                std::cout << "ACT," << healAt << ",priority,1,tos,0x10\n";
            }
        });
    }
    std::cout << "META,schema=2,topology=2bridges_3routers,measure_at=" << g_measureAt
        << ",stop=" << g_stop << ",drain=" << drain
        << ",loss_metric=ip_attempt_cohort,cwnd_gain=" << g_cwndGain << '\n';
    std::cout << "ROUTE,0,R1,10.1.2.0/24,10.1.3.2\nROUTE,0,R2,10.1.1.0/24,10.1.3.1\n"
        << "TOPO,S1,bridge,no_ip\nTOPO,S4,bridge,no_ip\n";
    Simulator::Schedule(Seconds(WIN), &Tick);
    Simulator::Schedule(Seconds(0), &SampleQueue);
    Simulator::Stop(Seconds(g_stop + drain)); Simulator::Run();
    monitor->CheckForLostPackets(Seconds(drain));
    double duration = g_stop - g_measureAt;
    const double missing = std::numeric_limits<double>::quiet_NaN();
    auto delay = [&](uint32_t f) { return g_cohort[f].rx ? g_cohort[f].delay / g_cohort[f].rx : missing; };
    auto loss = [&](uint32_t f) {
        auto& s = g_cohort[f]; return s.tx ? 100.0 * (s.tx - s.rx) / s.tx : missing;
    };
    auto jitter = [&](uint32_t f) {
        auto& s = g_cohort[f]; return s.jitterPairs ? s.jitter / s.jitterPairs : missing;
    };
    std::cout << std::fixed << std::setprecision(6)
        << "SUM," << g_goodputBytes[0] * 8 / duration / 1e6 << ','
        << (g_rttN ? g_rttSum / g_rttN : missing) << ','
        << delay(0) << ',' << loss(0) << ',' << jitter(0) << '\n'
        << "BG," << g_goodputBytes[1] * 8 / duration / 1e6 << ','
        << delay(1) << ',' << loss(1) << ',' << jitter(1) << '\n';
    for (uint32_t f = 0; f < 2; ++f)
    { std::cout << "COHORT," << (f ? "background" : "business") << ','
        << g_cohort[f].tx << ',' << g_cohort[f].rx << ',' << g_cohort[f].tx - g_cohort[f].rx << '\n'; }
    Simulator::Destroy();
    return 0;
}
